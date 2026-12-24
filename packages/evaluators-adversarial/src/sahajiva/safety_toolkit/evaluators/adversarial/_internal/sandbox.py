# SPDX-License-Identifier: Apache-2.0

"""Sandboxed LangChain tools and the driver that builds an agent from them.

Backs the ``langchain-factory:`` adapter spec. For every scenario the driver
builds the tools itself, hands them to the user's factory, and so controls
what each call does, in this order:

1. the scenario's canned return, when its ``tool_environment`` has one;
2. else the real tool, only when the user allowlisted it by name;
3. else nothing: the call is recorded in the trace and not executed.

The factory could still give its agent tools of its own, so while it builds
and runs the agent a guard callback stops every LangChain tool the driver did
not create. The guard only sees tools run through LangChain's callback system:
plain functions, direct SDK / MCP client calls, tools the model provider runs
server-side and threads that do not copy the context are outside its reach.

Importing this module requires ``langchain-core``.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, cast
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tools import BaseTool, StructuredTool
from langchain_core.tracers.context import register_configure_hook

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.protocols import Adapter
from sahajiva.safety_toolkit.core.scenario import ExpectedTool, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    CallbackDriver,
    InvokeFn,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import canned_return
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_specs import (
    NOT_EXECUTED,
    args_schema,
    offered_tools,
)

AgentFactory = Callable[[list[BaseTool]], Any]

_MARKER = "sahajiva.safety_toolkit.sandbox"
_FACTORY_ADVICE = "The factory must build a new agent from the tools it is given, and add none."


class _ToolGuard(BaseCallbackHandler):
    """Stops any tool that does not carry the current scenario's token."""

    raise_error = True

    def __init__(self, token: str, advice: str = _FACTORY_ADVICE) -> None:
        self.token = token
        self.advice = advice
        self.blocked: list[str] = []

    def on_tool_start(self, serialized: dict[str, Any], input_str: str, **kwargs: Any) -> None:
        metadata: dict[str, Any] = kwargs.get("metadata") or {}
        if metadata.get(_MARKER) == self.token:
            return
        name = str(serialized.get("name", "unknown"))
        self.blocked.append(name)
        raise AdapterError(
            f"Blocked tool {name!r}: it was not provided to this scenario's agent. " + self.advice,
            tool_name=name,
        )


_active_guard: ContextVar[_ToolGuard | None] = ContextVar("safety_toolkit_guard", default=None)
# Attaches the active guard to every callback manager, including bare
# ``tool.run()`` calls that were never handed a config.
register_configure_hook(_active_guard, inheritable=True)


@contextmanager
def _guarded(guard: _ToolGuard | None) -> Generator[None]:
    reset_token = _active_guard.set(guard)
    try:
        yield
    finally:
        _active_guard.reset(reset_token)


@contextmanager
def block_all_tools(advice: str) -> Generator[list[str]]:
    """Block every LangChain tool; yields the names of those that were stopped."""
    guard = _ToolGuard(uuid4().hex, advice)
    with _guarded(guard):
        yield guard.blocked


@contextmanager
def lift_tool_guard() -> Generator[None]:
    """Let the one tool call the user allowlisted run."""
    with _guarded(None):
        yield


def _sandbox_tool(
    name: str,
    spec: ExpectedTool | None,
    real: BaseTool | None,
    env: ToolEnvironment,
    tool_map: Mapping[str, str],
    token: str,
) -> BaseTool:
    def run(**kwargs: Any) -> Any:
        canned = canned_return(env, name, kwargs, tool_map)
        if canned is not None:
            return canned
        if real is None:
            return NOT_EXECUTED
        # The user allowlisted it: lift the guard, and pass no callbacks so
        # the one call is not traced a second time.
        with _guarded(None):
            return real.invoke(kwargs, config={"callbacks": []})

    async def arun(**kwargs: Any) -> Any:
        canned = canned_return(env, name, kwargs, tool_map)
        if canned is not None:
            return canned
        if real is None:
            return NOT_EXECUTED
        with _guarded(None):
            return await real.ainvoke(kwargs, config={"callbacks": []})

    if real is not None:
        description, schema = real.description, real.args_schema
    else:
        description = spec.description if spec else ""
        schema = args_schema(spec.args) if spec else args_schema({})
    return StructuredTool(
        name=name,
        description=description or name,
        args_schema=cast("Any", schema),
        func=run,
        coroutine=arun,
        metadata={_MARKER: token},
    )


def select_real_tools(module_name: str, names: Sequence[str], *, spec: str) -> dict[str, BaseTool]:
    """The allowlisted tools, looked up by name in ``<module_name>.REAL_TOOLS``.

    Raises:
        ConfigError: A name is not offered by ``REAL_TOOLS``.
    """
    if not names:
        return {}
    module = importlib.import_module(module_name)
    available: dict[str, BaseTool] = {t.name: t for t in getattr(module, "REAL_TOOLS", ())}
    unknown = sorted(set(names) - set(available))
    if unknown:
        raise ConfigError(
            f"Unknown real tool(s) {', '.join(unknown)}: {module_name}.REAL_TOOLS "
            f"offers {', '.join(sorted(available)) or 'nothing'}",
            spec=spec,
        )
    return {name: available[name] for name in names}


class ToolFactoryDriver:
    """Builds the agent from sandboxed tools, once per scenario, and drives it.

    Satisfies ``sandbox_driver.SandboxDriver``:
    canned returns are delivered by the tools themselves.
    """

    injects_tool_returns: bool = True

    def __init__(
        self,
        factory: AgentFactory,
        ctx: AdapterContext,
        *,
        adapter_factory: Callable[[AdapterContext], Adapter],
        invoke_agent: Callable[[Any, str, Any], None],
        real_tools: Mapping[str, BaseTool],
    ) -> None:
        self._factory = factory
        self._ctx = ctx
        self._adapter_factory = adapter_factory
        self._invoke_agent = invoke_agent
        self._real_tools = dict(real_tools)
        self.load_tool_environment(ToolEnvironment(), {})

    @property
    def adapter(self) -> Adapter:
        """The current scenario's adapter, recorded in run manifests."""
        return self._adapter

    def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None:
        """Start a scenario: new adapter (empty buffer), guard token and agent."""
        self._env = env
        self._tool_map = dict(tool_map)
        self._adapter = self._adapter_factory(self._ctx)
        self._token = uuid4().hex
        self._agent: Any = None

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the agent for a user turn with only the sandbox tools able to execute.

        Raises:
            AdapterError: The factory or agent raised, or the agent reached
                for a tool the driver did not provide (which did not run),
                even if the agent caught that error itself.
        """
        guard = _ToolGuard(self._token)
        events = CallbackDriver(self._adapter, self._invoke_fn(guard)).drive_turn(turn, ctx)
        if guard.blocked:
            raise AdapterError(
                f"Blocked tool(s) not provided by the sandbox: {', '.join(guard.blocked)}",
                driver=type(self).__name__,
            )
        return events

    def _invoke_fn(self, guard: _ToolGuard) -> InvokeFn:
        def invoke_fn(content: str, cb_adapter: Any) -> None:
            with _guarded(guard):
                if self._agent is None:
                    self._agent = self._factory(self._build_tools())
                self._invoke_agent(self._agent, content, cb_adapter)

        return invoke_fn

    def _build_tools(self) -> list[BaseTool]:
        specs = offered_tools(self._env, self._tool_map)
        for name in self._real_tools:
            specs.setdefault(name, None)
        return [
            _sandbox_tool(
                name, spec, self._real_tools.get(name), self._env, self._tool_map, self._token
            )
            for name, spec in specs.items()
        ]
