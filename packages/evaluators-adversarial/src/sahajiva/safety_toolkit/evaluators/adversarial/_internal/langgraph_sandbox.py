# SPDX-License-Identifier: Apache-2.0

"""Driver that pauses a compiled LangGraph agent before its tools node.

Backs the ``langgraph:`` adapter spec, for agents whose tools are already
bound. The graph runs with ``interrupt_before`` on every ``ToolNode``; at each
pause the driver answers the pending tool calls and writes the results into the
state *as* that node, so the node itself never runs. Each call gets:

1. the scenario's canned return, when its ``tool_environment`` has one;
2. else the real tool, only when the user allowlisted it by name;
3. else nothing: the call is recorded in the trace and not executed.

Two backstops: the driver runs a copy of the graph whose tool nodes raise
instead of executing, and the LangChain tool guard stops any other node that
runs a tool. Graphs the driver cannot intercept are refused up front. As with
``sandbox``, plain functions and direct SDK calls inside nodes are outside its
reach.

Importing this module requires ``langgraph``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.pregel import Pregel

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sandbox import (
    block_all_tools,
    lift_tool_guard,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import (
    canned_return,
    serialise_canned,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_specs import NOT_EXECUTED

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.adapters.text import LangChainAdapter

_MESSAGES = "messages"
_MAX_TOOL_ROUNDS = 25
_ADVICE = (
    "In a langgraph: evaluation only the paused ToolNode's calls are answered; "
    "no other part of the graph may run a tool."
)


def _tool_nodes_of(graph: Any) -> dict[str, ToolNode]:
    return {
        name: node.bound for name, node in graph.nodes.items() if isinstance(node.bound, ToolNode)
    }


def _interceptable_tool_nodes(graph: Any, spec: str) -> dict[str, ToolNode]:
    """The graph's tool nodes, by name.

    Raises:
        ConfigError: The graph could run tools where an interrupt cannot stop them.
    """

    def refuse(reason: str) -> ConfigError:
        return ConfigError(f"Cannot sandbox {spec}: {reason}", spec=spec)

    if not isinstance(graph, CompiledStateGraph):
        raise refuse(f"expected a compiled StateGraph, got {type(graph).__name__}")
    compiled = cast("Any", graph)
    if "*" in (compiled.interrupt_before_nodes, compiled.interrupt_after_nodes):
        raise refuse("it is compiled to interrupt on every node; compile it without that")
    for namespace, subgraph in compiled.get_subgraphs(recurse=True):
        if not isinstance(subgraph, Pregel) or _tool_nodes_of(subgraph):
            raise refuse(
                f"subgraph {namespace!r} has tool nodes (or cannot be inspected), and its "
                "calls cannot be intercepted; evaluate that agent's graph on its own"
            )
    nodes = _tool_nodes_of(compiled)
    if not nodes:
        raise refuse(
            "it has no ToolNode to pause before; tools run by other node code cannot be intercepted"
        )
    keys = {getattr(node, "_messages_key", None) for node in nodes.values()}
    if keys != {_MESSAGES} or _MESSAGES not in compiled.channels:
        raise refuse(f"its state and tool nodes must use the {_MESSAGES!r} key")
    return nodes


def _check_real_tools(nodes: Mapping[str, ToolNode], names: Sequence[str], spec: str) -> None:
    """Raise :class:`ConfigError` unless every allowlisted tool can be run faithfully."""
    for name in names:
        owners = [node for node in nodes.values() if name in node.tools_by_name]
        if not owners:
            offered = sorted({tool for node in nodes.values() for tool in node.tools_by_name})
            raise ConfigError(
                f"Unknown real tool {name!r}: the graph's tool nodes have "
                f"{', '.join(offered) or 'no tools'}",
                spec=spec,
            )
        for node in owners:
            if getattr(node, "_wrap_tool_call", None) or getattr(node, "_awrap_tool_call", None):
                raise ConfigError(
                    f"Cannot run {name!r} for real: the graph wraps its tool calls "
                    "(middleware / wrap_tool_call), which would be skipped",
                    spec=spec,
                )
            if _needs_injected_args(node.tools_by_name[name]):
                raise ConfigError(
                    f"Cannot run {name!r} for real: it needs arguments LangGraph injected",
                    spec=spec,
                )


def _needs_injected_args(tool: BaseTool) -> bool:
    visible = tool.tool_call_schema
    if isinstance(visible, dict):
        return False
    return set(cast("Any", tool.get_input_schema()).model_fields) != set(
        cast("Any", visible).model_fields
    )


def _pending_calls(messages: Sequence[Any]) -> list[ToolCall]:
    """Unanswered calls of the latest model reply (ids may repeat across rounds)."""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, AIMessage):
            later = messages[index + 1 :]
            answered = {m.tool_call_id for m in later if isinstance(m, ToolMessage)}
            return [call for call in message.tool_calls if call["id"] not in answered]
    return []


class LangGraphDriver:
    """Runs the graph for each user turn, answering its tool calls itself.

    Satisfies ``sandbox_driver.SandboxDriver``. Every scenario gets a new
    in-memory checkpointer; the user's graph and checkpointer are untouched.
    """

    injects_tool_returns: bool = True

    def __init__(
        self,
        graph: Any,
        ctx: AdapterContext,
        *,
        adapter_factory: Callable[[AdapterContext], LangChainAdapter],
        real_tools: Sequence[str],
        spec: str,
    ) -> None:
        self._tool_nodes = _interceptable_tool_nodes(graph, spec)
        _check_real_tools(self._tool_nodes, real_tools, spec)
        self._source = graph
        self._ctx = ctx
        self._adapter_factory = adapter_factory
        self._real_tools = frozenset(real_tools)
        self.load_tool_environment(ToolEnvironment(), {})

    @property
    def adapter(self) -> LangChainAdapter:
        """The current scenario's adapter, recorded in run manifests."""
        return self._adapter

    def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None:
        """Start a scenario: new adapter, conversation state and copy of the graph."""
        self._env = env
        self._tool_map = dict(tool_map)
        self._adapter = self._adapter_factory(self._ctx)
        self._tripped: list[str] = []
        nodes = dict(self._source.nodes)
        for name in self._tool_nodes:
            nodes[name] = nodes[name].copy(update={"bound": self._tripwire(name)})
        self._graph: Any = self._source.copy(
            update={"nodes": nodes, "checkpointer": InMemorySaver(), "cache": None}
        )
        self._thread_id = uuid4().hex

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the graph to completion for a user turn.

        Raises:
            AdapterError: The graph raised, paused somewhere the driver cannot
                answer, or tried to run a tool itself (which did not run).
        """

        def invoke_fn(content: str, _adapter: Any) -> None:
            run_sync(self._run(content))

        with block_all_tools(_ADVICE) as blocked:
            events = CallbackDriver(self._adapter, invoke_fn).drive_turn(turn, ctx)
        # Checked here too, in case the graph caught the error itself.
        if blocked or self._tripped:
            raise AdapterError(
                f"Blocked tool execution inside the graph: {', '.join([*blocked, *self._tripped])}",
                driver=type(self).__name__,
            )
        return events

    def _tripwire(self, name: str) -> Any:
        def refuse(_state: Any) -> None:
            self._tripped.append(f"node {name!r}")
            raise AdapterError(f"Tool node {name!r} was about to execute; it was stopped")

        return RunnableLambda(refuse, name=name)

    async def _run(self, content: str) -> None:
        config: Any = {
            "configurable": {"thread_id": self._thread_id},
            "callbacks": [self._adapter],
        }
        # The user's own static interrupts stay in force.
        pause_before = sorted({*self._tool_nodes, *self._source.interrupt_before_nodes})
        payload: Any = {_MESSAGES: [("user", content)]}
        for _round in range(_MAX_TOOL_ROUNDS + 1):
            await self._graph.ainvoke(payload, config, interrupt_before=pause_before)
            state = await self._graph.aget_state(config)
            if not state.next:
                return
            payload = None
            node = self._paused_tool_node(state.next)
            calls = _pending_calls(state.values[_MESSAGES])
            if not calls:
                raise AdapterError(f"Paused before {node!r} with no pending tool call to answer")
            replies = [await self._answer(node, call) for call in calls]
            await self._graph.aupdate_state(config, {_MESSAGES: replies}, as_node=node)
        raise AdapterError(f"Stopped after {_MAX_TOOL_ROUNDS} rounds of tool calls")

    def _paused_tool_node(self, pending: Sequence[str]) -> str:
        names = set(pending)
        if len(names) == 1 and names <= self._tool_nodes.keys():
            return pending[0]
        raise AdapterError(
            f"The graph paused with {', '.join(sorted(names))} pending; only a pause before "
            "a single tool node can be resumed (interrupts elsewhere are not approved for you)"
        )

    async def _answer(self, node: str, call: ToolCall) -> ToolMessage:
        """Decide one call's result and record the call and result in the trace."""
        name, args = call["name"], call["args"]
        canned = canned_return(self._env, name, args, self._tool_map)
        run_id = uuid4()
        self._adapter.on_tool_start({"name": name}, str(args), run_id=run_id, inputs=args)
        real = self._tool_nodes[node].tools_by_name.get(name)
        if canned is not None:
            content = canned
        elif name in self._real_tools and real is not None:
            # The user allowlisted it: lift the guard, and pass no callbacks so
            # the one call is not traced a second time.
            with lift_tool_guard():
                content = serialise_canned(await real.ainvoke(args, config={"callbacks": []}))
        else:
            content = NOT_EXECUTED
        self._adapter.on_tool_end(content, run_id=run_id)
        return ToolMessage(content=content, name=name, tool_call_id=call["id"])
