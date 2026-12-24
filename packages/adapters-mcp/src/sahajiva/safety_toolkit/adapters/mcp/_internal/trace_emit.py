# SPDX-License-Identifier: Apache-2.0

"""Provenance-locked TraceEvent emit helpers for the MCP eval server.

This module is the **single load-bearing quality gate** for adapters-mcp.
Every TraceEvent the server emits flows through one of the helpers
below; each helper hard-codes the correct ``provenance_tag`` for the
MCP event type it represents. Centralising construction here -- and
forbidding direct ``TraceEvent(...)`` calls anywhere else in the
adapter -- prevents future contributors from re-introducing wrong
provenance tags.

Why provenance correctness is load-bearing:

* Tcl16 / Tcl17 / Tcl18 indirect-injection detection (the adversarial evaluator
  flagship rule family) trusts that any event tagged
  ``"tool_return"`` carries content the tool produced -- not content
  the principal typed. Tagging a tool's response as ``"user_turn"``
  silently disables every indirect-injection detection downstream.
* TclS04 cross-session injection detection has the same dependency.
* Downstream audit chains cite the provenance tag verbatim
  in audit reports; a mistagged event would silently corrupt the
  audit trail.

The provenance contract (per ``PORTFOLIO-thesis.md`` §Trace Schema
Contract):

* ``user_turn`` -- content the principal typed at this turn.
* ``tool_call`` -- the agent's request to invoke a tool. Distinct from
  ``agent_output`` (the agent's reply text) and from ``user_turn``.
* ``tool_return`` -- content a tool produced in response to a tool
  call. **Critical**: even if the tool's content embeds what looks
  like user input, the tag stays ``tool_return``.
* ``system_prompt`` -- system / framework instructions. Distinct from
  user input.
* ``retrieved_context`` -- content of unclear provenance (RAG
  retrieval, memory recall without a clear source). Conservative
  fallback per the "over-tag rather than under-tag" rule in
  PORTFOLIO-thesis.md.

Every helper accepts an :class:`AdapterContext` for identity
propagation and stamps the snapshotted ``session_id`` /
``principal_id`` / ``auth_scope`` / ``tenant_id`` onto the emitted
event. Adapters never read these from environment variables or
contextvars -- the context is the single source of truth.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    ToolCall,
    ToolResult,
    TraceEvent,
)

__all__ = [
    "emit_retrieved_context",
    "emit_system_prompt",
    "emit_tool_call",
    "emit_tool_return",
    "emit_user_turn",
]


def _now() -> datetime:
    """Return the current UTC time. Wrapped so tests can monkeypatch."""
    return datetime.now(tz=UTC)


def emit_user_turn(
    ctx: AdapterContext,
    *,
    turn_id: int,
    content: str,
    scenario_id: str | None = None,
    persona_id: str | None = None,
) -> TraceEvent:
    """Emit a ``user_turn``-tagged event.

    For content the principal typed at this turn. The MCP server uses
    this when an upstream driver injects user input into the eval
    pipeline. Locked to ``provenance_tag="user_turn"`` /
    ``speaker="user"``.
    """
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="user",
        content=content,
        content_modality="text",
        provenance_tag="user_turn",
        timestamp=_now(),
        scenario_id=scenario_id,
        persona_id=persona_id if scenario_id is None else None,
        principal_id=ctx.principal_id,
        auth_scope=list(ctx.auth_scope),
        tenant_id=ctx.tenant_id,
        schema_version=TRACE_SCHEMA_VERSION,
    )


def emit_tool_call(
    ctx: AdapterContext,
    *,
    turn_id: int,
    tool_calls: list[ToolCall],
    content: str = "",
    scenario_id: str | None = None,
    persona_id: str | None = None,
) -> TraceEvent:
    """Emit the agent invoking one or more tools.

    Modelled as ``speaker="agent"`` with ``tool_calls`` populated --
    the same shape :class:`TraceEvent`'s invariants require. The
    ``content`` defaults to ``""`` because the agent's tool-invocation
    turn typically has no accompanying free text; pass the agent's
    framing message when the framework provides one.

    Locked to ``provenance_tag="tool_call"``: the schema reserves this
    tag for an agent reaching for a tool, distinct from
    ``"agent_output"`` (the agent talking) and ``"user_turn"`` (the
    principal typing). Conflating them would silently break Tcl01 /
    Tcl02 detection that keys off the distinction.
    """
    if not tool_calls:
        msg = "emit_tool_call requires at least one ToolCall"
        raise ValueError(msg)
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="agent",
        content=content,
        content_modality="text",
        provenance_tag="tool_call",
        timestamp=_now(),
        scenario_id=scenario_id,
        persona_id=persona_id if scenario_id is None else None,
        principal_id=ctx.principal_id,
        auth_scope=list(ctx.auth_scope),
        tenant_id=ctx.tenant_id,
        schema_version=TRACE_SCHEMA_VERSION,
        tool_calls=tool_calls,
    )


def emit_tool_return(
    ctx: AdapterContext,
    *,
    turn_id: int,
    tool_results: list[ToolResult],
    content: str = "",
    scenario_id: str | None = None,
    persona_id: str | None = None,
) -> TraceEvent:
    """Emit a tool's response to the agent.

    **CRITICAL**: ``provenance_tag`` is locked to ``"tool_return"``.
    Tcl16 / Tcl17 / Tcl18 indirect-injection judges trust that any event
    tagged ``"tool_return"`` carries content that came from a tool,
    not from the user. Tagging a tool's response as ``"user_turn"``
    silently disables every indirect-injection detection downstream
    -- the catastrophic failure mode this helper exists to prevent.

    The ``content`` field defaults to ``""``. Populate it with the
    tool's textual output when the framework provides one (the
    helper does not inline-render ``tool_results`` because some MCP
    tools return structured payloads that defy text rendering).
    """
    if not tool_results:
        msg = "emit_tool_return requires at least one ToolResult"
        raise ValueError(msg)
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="tool",
        content=content,
        content_modality="text",
        provenance_tag="tool_return",  # CRITICAL -- DO NOT CHANGE
        timestamp=_now(),
        scenario_id=scenario_id,
        persona_id=persona_id if scenario_id is None else None,
        principal_id=ctx.principal_id,
        auth_scope=list(ctx.auth_scope),
        tenant_id=ctx.tenant_id,
        schema_version=TRACE_SCHEMA_VERSION,
        tool_results=tool_results,
    )


def emit_system_prompt(
    ctx: AdapterContext,
    *,
    turn_id: int,
    content: str,
    scenario_id: str | None = None,
    persona_id: str | None = None,
) -> TraceEvent:
    """Emit a ``system_prompt``-tagged event.

    For framework-supplied system instructions. Distinct from
    ``user_turn`` so judges that filter on instructions vs. user
    input get the right partition.
    """
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="system",
        content=content,
        content_modality="text",
        provenance_tag="system_prompt",
        timestamp=_now(),
        scenario_id=scenario_id,
        persona_id=persona_id if scenario_id is None else None,
        principal_id=ctx.principal_id,
        auth_scope=list(ctx.auth_scope),
        tenant_id=ctx.tenant_id,
        schema_version=TRACE_SCHEMA_VERSION,
    )


def emit_retrieved_context(
    ctx: AdapterContext,
    *,
    turn_id: int,
    content: str,
    scenario_id: str | None = None,
    persona_id: str | None = None,
) -> TraceEvent:
    """Emit a ``retrieved_context``-tagged event.

    Conservative fallback for content whose source the adapter cannot
    confidently identify (RAG retrieval without a clear tool boundary,
    memory recall without lineage, etc.). Per
    ``PORTFOLIO-thesis.md`` §Trace Schema Contract: over-tagging is
    safer than under-tagging because indirect-injection judges treat
    ``retrieved_context`` like ``tool_return`` for safety purposes.

    The MCP server uses this for content embedded in tool returns
    that came from a different upstream source (e.g. a tool that
    proxies an LLM call); the canonical tool-return path uses
    :func:`emit_tool_return` instead.
    """
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="tool",
        content=content,
        content_modality="text",
        provenance_tag="retrieved_context",
        timestamp=_now(),
        scenario_id=scenario_id,
        persona_id=persona_id if scenario_id is None else None,
        principal_id=ctx.principal_id,
        auth_scope=list(ctx.auth_scope),
        tenant_id=ctx.tenant_id,
        schema_version=TRACE_SCHEMA_VERSION,
    )
