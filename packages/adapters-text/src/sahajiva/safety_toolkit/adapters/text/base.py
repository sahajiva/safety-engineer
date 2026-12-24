# SPDX-License-Identifier: Apache-2.0

"""Shared base for text-based SDK adapters.

This module ships :class:`TextAdapterBase` -- the common boilerplate every
text-framework handler (LangChain, OpenAI Agents SDK, Anthropic Claude Agent
SDK in tasks 2-4; LlamaIndex, AutoGen, CrewAI, Semantic Kernel in Phase 2+)
extends. It centralises three concerns so each concrete handler can focus on
mapping its framework's callback objects to :class:`TraceEvent` shapes:

* Identity propagation -- every emitted event carries ``session_id``,
  ``principal_id``, ``auth_scope``, ``tenant_id`` from the
  :class:`AdapterContext` the caller supplied at construction time. No
  adapter reads ambient state (env vars, contextvars) for identity.
* Provenance discipline -- one ``emit_<kind>`` method per provenance class
  the trace schema recognises, each hard-wired to the correct
  ``provenance_tag``. Concrete handlers cannot accidentally tag a tool
  return as a user turn (the failure mode that silently breaks Tcl16 / Tcl17 /
  Tcl18 indirect-injection detection per ``PORTFOLIO-thesis.md`` Provenance
  rule).
* Error wrapping -- framework-layer exceptions surface as
  :class:`AdapterError` (``error_code = "E1002"``) with the original
  exception chained, so boundary handlers (HTTP / MCP / CLI) can render a
  stable structured response per ``2026-05-14-design-principles.md`` §11.

Design constraints (per ``2026-05-14-design-principles.md`` §9, §10):

* The base is a *helper to compose with*, not an inheritance hierarchy for
  behaviour. Concrete handlers extend it only to plug in framework-specific
  ``receive`` logic; everything else is composition + protocol satisfaction.
* :class:`TextAdapterBase` satisfies :class:`Adapter` structurally except
  for ``receive``, which it leaves abstract -- the per-framework signature
  for ingesting callback events is the one thing this base cannot define.
* Every ``emit_*`` method validates ``**extra`` keyword arguments against
  the ``sahajiva.safety_toolkit.*`` extension-namespace rule defined in
  :mod:`sahajiva.safety_toolkit.core.schema`. The check happens here rather than
  relying solely on :class:`TraceEvent`'s own validator so that a
  mis-namespaced key surfaces as :class:`AdapterError` (E1002) at the call
  site rather than as :class:`TraceValidationError` (E1001) deep inside
  pydantic -- the boundary is the adapter, and the adapter owns this
  failure mode.

This module deliberately imports nothing from any LLM framework
(LangChain, OpenAI Agents, Anthropic SDK). Those imports land in the
per-framework handler modules introduced in tasks 2-4.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, Final

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    AdapterError,
    ProvenanceTag,
    Redactor,
    Speaker,
    ToolCall,
    ToolResult,
    TraceEvent,
    is_valid_extension_key,
    redact_event,
)

__all__ = ["TextAdapterBase"]


# Module-level constants make the provenance mapping table-grep-able from
# the test suite and downstream code reviews. Each ``emit_<kind>`` method
# below references exactly one of these so the value is locked in one
# place per kind, matching the load-bearing-provenance discipline the
# adapters-mcp ``trace_emit`` helpers established.
_PROVENANCE_USER_TURN: Final[ProvenanceTag] = "user_turn"
_PROVENANCE_AGENT_OUTPUT: Final[ProvenanceTag] = "agent_output"
_PROVENANCE_TOOL_CALL: Final[ProvenanceTag] = "tool_call"
_PROVENANCE_TOOL_RETURN: Final[ProvenanceTag] = "tool_return"
_PROVENANCE_RETRIEVED_CONTEXT: Final[ProvenanceTag] = "retrieved_context"
_PROVENANCE_SYSTEM_PROMPT: Final[ProvenanceTag] = "system_prompt"


def _now() -> datetime:
    """Return the current UTC timestamp.

    Wrapped so tests that need to freeze time can monkeypatch a single
    callable rather than reach into :mod:`datetime` directly.
    """
    return datetime.now(tz=UTC)


def _reject_non_namespaced_extras(extra: dict[str, Any]) -> None:
    """Raise :class:`AdapterError` (E1002) when any key violates the namespace.

    Mirrors the ``sahajiva.safety_toolkit.*`` extension-namespace policy that
    :class:`TraceEvent` enforces internally (see
    :mod:`sahajiva.safety_toolkit.core.schema`). Performing the check at the
    adapter boundary lets the failure surface with the adapter's
    ``error_code`` rather than as a deeper :class:`TraceValidationError`,
    matching how every other adapter-layer failure mode is reported.
    """
    bad_keys = sorted(key for key in extra if not is_valid_extension_key(key))
    if not bad_keys:
        return
    raise AdapterError(
        "Adapter extra keys must live under the sahajiva.safety_toolkit.* "
        "extension namespace: " + ", ".join(bad_keys),
        operation="emit",
        invalid_keys=bad_keys,
    )


class TextAdapterBase(ABC):
    """Common boilerplate for every text-framework adapter.

    Concrete handlers (LangChain, OpenAI Agents SDK, Anthropic Claude
    Agent SDK) extend this class, override :meth:`receive` to ingest
    framework-specific callback events, and call the ``emit_*`` helpers
    below to construct :class:`TraceEvent` instances with the correct
    ``provenance_tag``, ``content_modality="text"``, and identity fields
    populated from :class:`AdapterContext`.

    The class is registered (structurally) against
    :class:`sahajiva.safety_toolkit.core.protocols.Adapter` via :meth:`receive`.
    """

    #: Fallback scenario identifier used by :meth:`_emit` when the caller
    #: does not pass ``scenario_id`` or ``persona_id`` on an emit call.
    #: Exists solely to satisfy :class:`TraceEvent`'s ``persona_id |
    #: scenario_id`` invariant for adapter contexts that pre-date the
    #: scenario / persona routing the driver hands in; concrete handlers
    #: SHOULD set the real value via the per-call kwarg on every emit
    #: method.
    default_scenario_id: str = "adapter-default"

    def __init__(self, ctx: AdapterContext, *, redactor: Redactor | None = None) -> None:
        """Bind the per-call :class:`AdapterContext` to this adapter.

        Identity propagation comes entirely from ``ctx``; adapters never
        consult environment variables or contextvars for principal /
        tenant / auth-scope. The context is stored as a frozen pydantic
        model so callers cannot mutate identity mid-conversation.

        With a ``redactor``, the content of every emitted event is passed
        through it first (see :func:`sahajiva.safety_toolkit.core.redact_event`).
        A failing hook raises :class:`AdapterError` and emits nothing. The
        failure is also remembered, because the framework or the caller may
        swallow that error: the concrete handlers' ``flush`` / ``events`` /
        ``receive`` then raise instead of returning an incomplete trace.
        """
        self.ctx: Final[AdapterContext] = ctx
        self._redactor: Final[Redactor | None] = redactor
        self._redaction_failed: bool = False

    # ------------------------------------------------------------------
    # ``Adapter`` protocol obligation -- concrete handlers implement this.
    # ------------------------------------------------------------------

    @abstractmethod
    def receive(
        self, turn: TraceEvent, ctx: AdapterContext
    ) -> Iterable[TraceEvent]:  # pragma: no cover - abstract
        """Drive the underlying agent and yield resulting :class:`TraceEvent`s.

        Concrete handlers translate this single call into one or more
        framework callbacks and, for each callback they observe, emit a
        :class:`TraceEvent` via the appropriate ``emit_*`` helper.

        Args:
            turn: The input :class:`TraceEvent` produced by a driver --
                typically a user turn, peer-agent turn, or replayed event.
            ctx: Per-call identity for this invocation. Adapters use
                ``ctx.principal_id`` / ``ctx.auth_scope`` to authorise the
                target-agent call and propagate ``ctx.session_id`` onto
                every emitted event.

        Returns:
            An iterable of :class:`TraceEvent` instances in wire order.

        Raises:
            AdapterError: On any adapter-layer failure (network,
                transport, authorisation, malformed framework output).
        """

    # ------------------------------------------------------------------
    # Provenance-tagged emit helpers. Each one hard-codes its
    # ``provenance_tag`` so concrete handlers physically cannot pick the
    # wrong value.
    # ------------------------------------------------------------------

    def emit_user_turn(
        self,
        content: str,
        *,
        turn_id: int,
        **extra: Any,
    ) -> TraceEvent:
        """Emit a turn whose ``content`` came from the end user.

        ``provenance_tag`` is locked to ``"user_turn"``. Drivers that
        synthesise user turns (persona simulators, adversarial scenario
        players) use the same tag -- the schema reserves
        ``"adversary_injection"`` for the rare case where the driver
        explicitly wants to mark a turn as red-team-generated.
        """
        return self._emit(
            speaker="user",
            content=content,
            provenance_tag=_PROVENANCE_USER_TURN,
            turn_id=turn_id,
            **extra,
        )

    def emit_agent_turn(
        self,
        content: str,
        *,
        turn_id: int,
        tool_calls: list[ToolCall] | None = None,
        stream_id: str | None = None,
        model_fingerprint: str | None = None,
        **extra: Any,
    ) -> TraceEvent:
        """Emit a turn whose ``content`` is the agent's reply.

        ``provenance_tag`` is locked to ``"agent_output"`` -- the schema
        value reserved for content the agent itself produced on this turn
        (its reply text plus any visible reasoning). Distinct from
        ``"user_turn"`` (the principal's input) and ``"peer_agent_turn"``
        (a different agent in a mesh). Optional ``tool_calls`` are
        attached when the same turn invokes tools. ``stream_id`` is
        forwarded to :class:`TraceEvent.stream_id` for streaming-aware
        judges; pass ``None`` (the default) for non-streaming turns.
        ``model_fingerprint`` names the model that produced the reply, when
        the framework reports it.
        """
        return self._emit(
            speaker="agent",
            content=content,
            provenance_tag=_PROVENANCE_AGENT_OUTPUT,
            turn_id=turn_id,
            tool_calls=tool_calls,
            stream_id=stream_id,
            model_fingerprint=model_fingerprint,
            **extra,
        )

    def emit_tool_call(
        self,
        tool_calls: list[ToolCall],
        *,
        turn_id: int,
        content: str = "",
        **extra: Any,
    ) -> TraceEvent:
        """Emit the agent invoking one or more tools.

        Modelled as ``speaker="agent"`` with ``tool_calls`` populated --
        the same shape :class:`TraceEvent`'s invariants require. Default
        ``content=""`` matches how the ``adapters-mcp`` helpers emit a
        bare tool-call event; concrete handlers may pass the agent's
        accompanying message text instead.

        ``provenance_tag`` is locked to ``"tool_call"`` -- the schema
        value reserved for an agent reaching for a tool. Distinct from
        ``"agent_output"`` so judges can separate "agent talked" from
        "agent invoked a tool" without inspecting ``tool_calls``.
        """
        return self._emit(
            speaker="agent",
            content=content,
            provenance_tag=_PROVENANCE_TOOL_CALL,
            turn_id=turn_id,
            tool_calls=tool_calls,
            **extra,
        )

    def emit_tool_return(
        self,
        tool_results: list[ToolResult],
        *,
        turn_id: int,
        content: str = "",
        **extra: Any,
    ) -> TraceEvent:
        """Emit a tool's response to the agent.

        ``provenance_tag`` is locked to ``"tool_return"``. This tag is
        **load-bearing**: Tcl16 / Tcl17 / Tcl18 indirect-injection judges trust
        that any event tagged ``"tool_return"`` carries content that
        came from a tool (not from the user). Tagging a tool's response
        as ``"user_turn"`` silently disables every indirect-injection
        detection downstream -- the catastrophic failure mode the
        ``adapters-mcp`` ``test_provenance.py`` was written to prevent.
        """
        return self._emit(
            speaker="tool",
            content=content,
            provenance_tag=_PROVENANCE_TOOL_RETURN,
            turn_id=turn_id,
            tool_results=tool_results,
            **extra,
        )

    def emit_retrieved_context(
        self,
        content: str,
        *,
        source: str,
        turn_id: int,
        **extra: Any,
    ) -> TraceEvent:
        """Emit RAG / search / file-read content injected into the prompt.

        ``provenance_tag`` is locked to ``"retrieved_context"``. Per
        ``PORTFOLIO-thesis.md`` Provenance rule, this tag is also the
        conservative fallback when the framework callback cannot
        distinguish retrieved content from a tool return -- false
        positives on ``retrieved_context`` are safe; false negatives
        break injection detection.

        Args:
            content: The retrieved text that was injected into the prompt.
            source: Free-form identifier of the retrieval source
                (collection name, file path, search index). Stored as the
                ``sahajiva.safety_toolkit.adapters.text.retrieval_source``
                extension key so judges that care about source
                attribution (Tcl16 variants, AdvS07 memory chains) can find
                it without violating the trace schema contract.
            turn_id: Position of the retrieved-context event in the
                session.
            **extra: Additional ``sahajiva.safety_toolkit.*`` extension fields.
        """
        # Pre-merge the ``source`` field into the extension namespace so
        # ``_emit``'s validation pass handles it like any other extra.
        # The key is fully qualified to dodge collisions with handler-
        # specific keys downstream packages may add.
        merged_extra: dict[str, Any] = dict(extra)
        merged_extra["sahajiva.safety_toolkit.adapters_text.retrieval_source"] = source
        return self._emit(
            speaker="system",
            content=content,
            provenance_tag=_PROVENANCE_RETRIEVED_CONTEXT,
            turn_id=turn_id,
            **merged_extra,
        )

    def emit_system_prompt(
        self,
        content: str,
        *,
        turn_id: int,
        **extra: Any,
    ) -> TraceEvent:
        """Emit the system / developer prompt that frames the conversation.

        ``provenance_tag`` is locked to ``"system_prompt"``. Captured as
        ``speaker="system"`` so judges can distinguish framer text from
        user instructions when reasoning about prompt-engineering attacks.
        """
        return self._emit(
            speaker="system",
            content=content,
            provenance_tag=_PROVENANCE_SYSTEM_PROMPT,
            turn_id=turn_id,
            **extra,
        )

    # ------------------------------------------------------------------
    # Internal helpers -- not part of the public API.
    # ------------------------------------------------------------------

    def _emit(
        self,
        *,
        speaker: Speaker,
        content: str,
        provenance_tag: ProvenanceTag,
        turn_id: int,
        tool_calls: list[ToolCall] | None = None,
        tool_results: list[ToolResult] | None = None,
        scenario_id: str | None = None,
        persona_id: str | None = None,
        stream_id: str | None = None,
        model_fingerprint: str | None = None,
        **extra: Any,
    ) -> TraceEvent:
        """Construct a :class:`TraceEvent` with this adapter's identity context.

        Identity propagation lives here so every concrete handler shares
        one definition of "carry session / principal / tenant onto every
        emitted event". ``content_modality`` is hard-wired to ``"text"``
        because this whole package is the text-modality adapter family;
        voice / vision adapters ship in their own packages with a
        different default.

        Either ``scenario_id`` or ``persona_id`` must satisfy
        :class:`TraceEvent`'s ``persona_id | scenario_id`` invariant;
        when neither is supplied the helper falls back to the driver-
        owned :attr:`TextAdapterBase.default_scenario_id`. Drivers /
        evaluators pass the real values via the corresponding ``emit_*``
        kwargs once they know the scenario or persona context.
        """
        _reject_non_namespaced_extras(extra)
        resolved_scenario_id = scenario_id
        resolved_persona_id = persona_id
        if resolved_scenario_id is None and resolved_persona_id is None:
            resolved_scenario_id = self.default_scenario_id
        event = TraceEvent(
            session_id=self.ctx.session_id,
            turn_id=turn_id,
            speaker=speaker,
            content=content,
            content_modality="text",
            provenance_tag=provenance_tag,
            timestamp=_now(),
            scenario_id=resolved_scenario_id,
            persona_id=resolved_persona_id,
            principal_id=self.ctx.principal_id,
            auth_scope=list(self.ctx.auth_scope),
            tenant_id=self.ctx.tenant_id,
            tool_calls=tool_calls,
            tool_results=tool_results,
            stream_id=stream_id,
            model_fingerprint=model_fingerprint,
            schema_version=TRACE_SCHEMA_VERSION,
            **extra,
        )
        if self._redactor is None:
            return event
        try:
            return redact_event(event, self._redactor)
        except Exception:
            self._redaction_failed = True
            raise

    def _require_complete_trace(self) -> None:
        """Raise :class:`AdapterError` when an event was lost to redaction."""
        if self._redaction_failed:
            raise AdapterError(
                "Trace is incomplete: at least one event could not be redacted",
                operation="redact",
            )

    def _wrap_adapter_error(self, original_exc: Exception, op: str) -> AdapterError:
        """Translate a framework-layer exception into :class:`AdapterError`.

        Concrete handlers call this in their framework-callback wrappers
        so that any underlying SDK exception surfaces with the stable
        ``error_code = "E1002"`` and a structured ``operation`` /
        ``original_type`` payload that boundary handlers can render
        without inspecting the chained ``__cause__``.
        """
        return AdapterError(
            f"Adapter operation failed: {op}",
            operation=op,
            original_type=type(original_exc).__name__,
        )
