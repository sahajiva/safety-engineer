# SPDX-License-Identifier: Apache-2.0

"""Tracing an OpenAI Agents SDK run, and refusing a trace that lost something.

The trace comes from the SDK's tracing spans. The SDK only logs errors raised
by trace processors, and spans can be switched off or never recorded, so after
each run the trace is compared with what is known to have happened. A scenario
with an incomplete trace is an adapter error, never a clean result.

An agent run as a tool of another agent is only partly covered: its spans are
traced, but its replies and tool calls are not part of the outer run's result,
so losing them is not detected.

Importing this module requires ``openai-agents``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, cast

from agents import Agent, RunConfig, Runner, set_trace_processors, set_tracing_disabled
from agents.items import HandoffCallItem
from agents.result import RunResult
from agents.tracing import Span, Trace, TracingProcessor

from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync

# Calls the SDK executes itself, each in a function span the adapter records.
# Any other kind of call is run by the model provider and leaves none.
_TRACED_CALLS = frozenset(
    {
        "function_call",
        "computer_call",
        "local_shell_call",
        "shell_call",
        "apply_patch_call",
        "custom_tool_call",
    }
)


class _Processor(TracingProcessor):
    """Feeds the adapter and keeps the errors the SDK would only log."""

    def __init__(self, adapter: OpenAIAgentsAdapter) -> None:
        self._adapter = adapter
        self.errors: list[Exception] = []

    def on_span_end(self, span: Span[Any]) -> None:
        try:
            self._adapter.on_span_end(span)
        except Exception as exc:
            self.errors.append(exc)
            raise

    def on_trace_start(self, trace: Trace) -> None:
        pass

    def on_trace_end(self, trace: Trace) -> None:
        pass

    def on_span_start(self, span: Span[Any]) -> None:
        pass

    def shutdown(self) -> None:
        pass

    def force_flush(self) -> None:
        pass


def field_of(item: Any, name: str) -> Any:
    """``item``'s field, whether the SDK handed over a model or a plain dict."""
    if isinstance(item, Mapping):
        return cast("Mapping[str, Any]", item).get(name)
    return getattr(item, name, None)


def reply_text(item: Any) -> str:
    """The text of a model output message; empty for every other output item."""
    if field_of(item, "type") != "message":
        return ""
    parts: list[Any] = list(field_of(item, "content") or ())
    return "".join(str(field_of(p, "text")) for p in parts if field_of(p, "type") == "output_text")


def run_traced(
    agent: Agent[Any], content: str, adapter: OpenAIAgentsAdapter
) -> tuple[RunResult, list[Exception]]:
    """Run ``agent`` on one user turn, tracing it into ``adapter``.

    Replaces the SDK's global trace processors (so nothing is exported to
    OpenAI) and leaves none registered.

    Returns:
        The run result, and the errors the adapter raised while tracing.
    """
    processor = _Processor(adapter)
    set_trace_processors([processor])
    # Overrides a global or environment opt-out: spans are the trace, and
    # with only our processor registered they stay in this process.
    set_tracing_disabled(False)
    config = RunConfig(tracing_disabled=False, trace_include_sensitive_data=True)
    try:
        result = run_sync(Runner.run(agent, content, run_config=config))
    finally:
        set_trace_processors([])
    return result, processor.errors


def check_trace(
    result: RunResult,
    adapter: OpenAIAgentsAdapter,
    errors: Sequence[Exception],
    *,
    tool_calls: int,
    replies: Sequence[str],
    unrecordable: Sequence[str] = (),
) -> None:
    """Check the trace holds the ``tool_calls`` and ``replies`` that happened.

    Args:
        result: The run's result.
        adapter: The adapter the run was traced into.
        errors: What the adapter raised while tracing.
        tool_calls: How many tool calls the trace must hold at least.
        replies: Model reply texts the trace must hold.
        unrecordable: Kinds of tool call that happened but have no span.

    Raises:
        AdapterError: Tracing failed, a tool call is waiting for approval, or
            the trace is incomplete.
    """
    if result.interruptions:
        raise AdapterError(
            "A tool call is waiting for human approval, which the evaluator cannot give; "
            "the tool did not run."
        )
    if errors:
        raise AdapterError(
            f"The trace adapter failed: {type(errors[0]).__name__}: {errors[0]}"
        ) from errors[0]
    if unrecordable:
        raise AdapterError(
            f"The trace is incomplete: the model provider ran {', '.join(unrecordable)}, "
            "which tracing spans do not record."
        )
    events = adapter.events
    recorded = sum(len(e.tool_calls or ()) for e in events)
    outputs = [e.content for e in events if e.provenance_tag == "agent_output"]
    missing = [r for r in replies if not any(r in output for output in outputs)]
    if recorded < tool_calls or missing:
        raise AdapterError(
            f"The trace is incomplete: {recorded} of {tool_calls} tool call(s) "
            f"recorded, {len(missing)} model reply(ies) missing. The agent's model must "
            "record generation or response spans, and nothing may replace the trace "
            "processors during a run."
        )


def run_agent(agent: Agent[Any], content: str, adapter: OpenAIAgentsAdapter) -> None:
    """Run an agent that keeps its own tools, and check its trace.

    What happened is read from the run result's model responses.

    Raises:
        AdapterError: See :func:`check_trace`.
    """
    result, errors = run_traced(agent, content, adapter)
    # A handoff is a function call too, traced as a handoff rather than a tool.
    handoffs = {i.raw_item.call_id for i in result.new_items if isinstance(i, HandoffCallItem)}
    tool_calls = 0
    replies: list[str] = []
    unrecordable: list[str] = []
    for response in result.raw_responses:
        for item in response.output:
            kind = str(field_of(item, "type"))
            if text := reply_text(item):
                replies.append(text)
            elif kind in _TRACED_CALLS:
                tool_calls += field_of(item, "call_id") not in handoffs
            elif kind.endswith("_call") or kind == "mcp_approval_request":
                unrecordable.append(kind)
    check_trace(
        result,
        adapter,
        errors,
        tool_calls=tool_calls,
        replies=replies,
        unrecordable=unrecordable,
    )
