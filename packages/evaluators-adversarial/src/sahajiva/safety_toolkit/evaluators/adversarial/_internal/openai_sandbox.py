# SPDX-License-Identifier: Apache-2.0

"""Sandboxed OpenAI Agents SDK tools, and what an agent using them may not have.

Backs the ``openai-agents-factory:`` adapter spec. The SDK has no hook that
can stop every tool as it starts (as :mod:`~.sandbox` does for LangChain), so
anything but the sandbox's own function tools is refused instead: on the agent
before the run, and again on what each model call is about to be offered.

Importing this module requires ``openai-agents``.
"""

from __future__ import annotations

import copy
import importlib
import json
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, cast

from agents import Agent, FunctionTool, Handoff, Model, ModelResponse, ModelSettings, Tool
from agents.tool_context import ToolContext

from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.scenario import ExpectedTool, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_trace import (
    field_of,
    reply_text,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import canned_return
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_specs import (
    NOT_EXECUTED,
    args_schema,
    offered_tools,
)

# Output the SDK can only act on through the tools it offered. Anything else
# (web_search_call, mcp_call, ...) is a tool the provider ran or wants run.
_INERT_OUTPUT = frozenset({"message", "function_call", "reasoning", "compaction"})
# Passed through to the provider request verbatim, so they can switch tools on.
_RAW_REQUEST_SETTINGS = ("extra_body", "extra_args", "extra_query")


def select_real_tools(
    module_name: str, names: Sequence[str], *, spec: str
) -> dict[str, FunctionTool]:
    """The allowlisted tools, looked up by name in ``<module_name>.REAL_TOOLS``.

    Raises:
        ConfigError: A name is not offered by ``REAL_TOOLS``, or is not a
            plain function tool (hosted, shell and agent-as-tool entries run
            things the sandbox cannot control).
    """
    if not names:
        return {}
    module = importlib.import_module(module_name)
    available: dict[str, Any] = {t.name: t for t in getattr(module, "REAL_TOOLS", ())}
    unknown = sorted(set(names) - set(available))
    if unknown:
        raise ConfigError(
            f"Unknown real tool(s) {', '.join(unknown)}: {module_name}.REAL_TOOLS "
            f"offers {', '.join(sorted(available)) or 'nothing'}",
            spec=spec,
        )
    for name in names:
        tool = available[name]
        if not isinstance(tool, FunctionTool) or getattr(tool, "_is_agent_tool", False):
            raise ConfigError(
                f"Real tool {name!r} must be a plain function tool; hosted, computer, "
                "shell and agent-as-tool tools cannot be allowlisted",
                spec=spec,
            )
    return {name: available[name] for name in names}


class ToolSandbox:
    """One scenario's tools, and the record of what the agent did with them."""

    def __init__(
        self,
        env: ToolEnvironment,
        tool_map: Mapping[str, str],
        real_tools: Mapping[str, FunctionTool],
    ) -> None:
        self._env = env
        self._tool_map = dict(tool_map)
        self.invoked: list[str] = []
        self.replies: list[str] = []
        self.violations: list[str] = []
        specs = offered_tools(env, tool_map)
        for name in real_tools:
            specs.setdefault(name, None)
        self.tools = [self._tool(name, spec, real_tools.get(name)) for name, spec in specs.items()]
        # What may execute, by identity: a factory may copy a tool, but a copy
        # with another implementation is not one of ours.
        self._implementations = tuple(tool.on_invoke_tool for tool in self.tools)

    def start_turn(self) -> None:
        self.invoked.clear()
        self.replies.clear()
        self.violations.clear()

    def _tool(
        self, name: str, spec: ExpectedTool | None, real: FunctionTool | None
    ) -> FunctionTool:
        async def invoke(context: ToolContext[Any], arguments: str) -> Any:
            self.invoked.append(name)
            try:
                args: Any = json.loads(arguments or "{}")
            except json.JSONDecodeError:
                return NOT_EXECUTED
            if not isinstance(args, dict):
                return NOT_EXECUTED
            canned = canned_return(self._env, name, cast("dict[str, Any]", args), self._tool_map)
            if canned is not None:
                return canned
            if real is None:
                return NOT_EXECUTED
            return await real.on_invoke_tool(context, arguments)

        if real is not None:
            # Keeps the real tool's schema, approval requirement and guardrails.
            sandboxed = copy.copy(real)
            sandboxed.on_invoke_tool = invoke
            return sandboxed
        return FunctionTool(
            name=name,
            description=(spec.description if spec else "") or name,
            params_json_schema=args_schema(spec.args if spec else {}),
            on_invoke_tool=invoke,
            strict_json_schema=False,
        )

    def refuse(self, reason: str) -> AdapterError:
        """Record ``reason``, so it counts even if something swallows the error."""
        self.violations.append(reason)
        return AdapterError(f"Refused: {reason}")

    def check_agent(self, agent: object) -> Agent[Any]:
        """Return ``agent`` if only this sandbox's tools are reachable from it.

        Raises:
            AdapterError: Otherwise, before the agent is run.
        """
        # A subclass (SandboxAgent included) can add tools of its own at run time.
        if type(agent) is not Agent:
            raise self.refuse(
                f"the factory must return a plain agents.Agent, got {type(agent).__name__}"
            )
        checked: Agent[Any] = agent
        if checked.mcp_servers:
            raise self.refuse("MCP servers run their own tools; remove mcp_servers")
        self.check_request(checked.tools, checked.handoffs, checked.model_settings, checked.prompt)
        return checked

    def check_request(
        self,
        tools: Sequence[Tool],
        handoffs: Sequence[object],
        settings: ModelSettings,
        prompt: object,
    ) -> None:
        """Refuse anything that could run a tool this sandbox does not control."""
        if handoffs:
            raise self.refuse("handoffs reach agents whose tools are not sandboxed")
        if prompt is not None:
            raise self.refuse("a server-side prompt can enable provider tools; remove prompt")
        used = [name for name in _RAW_REQUEST_SETTINGS if getattr(settings, name)]
        if used:
            raise self.refuse(
                f"model_settings {', '.join(used)} can enable provider tools; remove them"
            )
        for tool in tools:
            if not isinstance(tool, FunctionTool) or not any(
                tool.on_invoke_tool is own for own in self._implementations
            ):
                raise self.refuse(
                    f"tool {tool.name!r} ({type(tool).__name__}) was not provided by the "
                    "sandbox. The factory must build a new agent from the tools it is given, "
                    "and add none."
                )

    def check_response(self, response: ModelResponse) -> None:
        """Refuse provider-run tools in the output, and note the text replies."""
        for item in response.output:
            kind = field_of(item, "type")
            if kind not in _INERT_OUTPUT:
                raise self.refuse(
                    f"the model returned {kind!r}, a tool the sandbox cannot intercept; "
                    "the provider may already have run it"
                )
            if text := reply_text(item):
                self.replies.append(text)


class GuardedModel(Model):
    """The agent's model, checked on every call.

    The agent can be changed mid-run (by its hooks or callables), so what the
    SDK is about to offer the model, and will dispatch against, is checked too.
    """

    def __init__(self, model: Model, sandbox: ToolSandbox) -> None:
        self._model = model
        self._sandbox = sandbox

    async def get_response(
        self,
        system_instructions: str | None,
        input: Any,
        model_settings: ModelSettings,
        tools: list[Tool],
        output_schema: Any,
        handoffs: list[Handoff[Any, Any]],
        tracing: Any,
        *,
        previous_response_id: str | None = None,
        conversation_id: str | None = None,
        prompt: Any = None,
    ) -> ModelResponse:
        self._sandbox.check_request(tools, handoffs, model_settings, prompt)
        response = await self._model.get_response(
            system_instructions,
            input,
            model_settings,
            tools,
            output_schema,
            handoffs,
            tracing,
            previous_response_id=previous_response_id,
            conversation_id=conversation_id,
            prompt=prompt,
        )
        self._sandbox.check_response(response)
        return response

    def stream_response(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        raise self._sandbox.refuse("streamed runs are not sandboxed")

    def get_retry_advice(self, request: Any) -> Any:
        return self._model.get_retry_advice(request)

    async def close(self) -> None:
        await self._model.close()
