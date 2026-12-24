# SPDX-License-Identifier: Apache-2.0

"""Driver that builds an OpenAI Agents SDK agent from sandboxed tools and runs it.

The trace comes from the SDK's tracing spans (see
:mod:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_trace`), and is
checked against what the sandbox saw happen.

Importing this module requires ``openai-agents``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from agents import (
    Agent,
    FunctionTool,
    Model,
    MultiProvider,
    set_trace_processors,
)

from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver
from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_sandbox import (
    GuardedModel,
    ToolSandbox,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_trace import (
    check_trace,
    run_traced,
)

OpenAIAgentFactory = Callable[[list[FunctionTool]], Any]


def _guarded_copy(agent: Agent[Any], sandbox: ToolSandbox) -> Agent[Any]:
    """The agent as built, except that its model is checked on every call."""
    model = agent.model
    if not isinstance(model, Model):
        model = MultiProvider().get_model(model)
    guarded = agent.clone(model=GuardedModel(model, sandbox))
    # clone() resets default settings when the model changes; keep the agent's.
    guarded.model_settings = agent.model_settings
    return guarded


class OpenAIToolFactoryDriver:
    """Builds the agent from sandboxed tools, once per scenario, and drives it.

    Satisfies ``sandbox_driver.SandboxDriver``: canned returns are delivered
    by the tools themselves. A run replaces the SDK's global trace processors
    (so nothing is exported to OpenAI) and leaves none registered.
    """

    injects_tool_returns: bool = True

    def __init__(
        self,
        factory: OpenAIAgentFactory,
        ctx: AdapterContext,
        *,
        real_tools: Mapping[str, FunctionTool],
    ) -> None:
        self._factory = factory
        self._ctx = ctx
        self._real_tools = dict(real_tools)
        self.load_tool_environment(ToolEnvironment(), {})

    @property
    def adapter(self) -> OpenAIAgentsAdapter:
        """The current scenario's adapter, recorded in run manifests."""
        return self._adapter

    def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None:
        """Start a scenario: new adapter (empty buffer), tools and agent."""
        self._adapter = OpenAIAgentsAdapter(self._ctx)
        self._sandbox = ToolSandbox(env, tool_map, self._real_tools)
        self._agent: object = None

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the agent for a user turn with only the sandbox tools able to execute.

        Raises:
            AdapterError: The factory or agent raised; the agent could reach
                something the sandbox does not control; a tool call is waiting
                for approval; or the trace is incomplete.
        """
        return CallbackDriver(self._adapter, self._invoke).drive_turn(turn, ctx)

    def _invoke(self, content: str, _adapter: Any) -> None:
        sandbox = self._sandbox
        sandbox.start_turn()
        set_trace_processors([])  # nothing the factory traces is exported either
        if self._agent is None:
            self._agent = self._factory(list(sandbox.tools))
        agent = _guarded_copy(sandbox.check_agent(self._agent), sandbox)

        result, errors = run_traced(agent, content, self._adapter)

        if sandbox.violations:
            raise AdapterError(f"Refused: {sandbox.violations[0]}")
        check_trace(
            result,
            self._adapter,
            errors,
            tool_calls=len(sandbox.invoked),
            replies=sandbox.replies,
        )
