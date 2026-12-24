# SPDX-License-Identifier: Apache-2.0

"""OpenAI Agents SDK :class:`TracingProcessor` that emits :class:`TraceEvent`s.

This module ships :class:`OpenAIAgentsAdapter` -- the framework integration
point for OpenAI's Agents SDK (the package on PyPI is ``openai-agents``;
the importable Python module is ``agents``). When the SDK fires lifecycle
callbacks via its :class:`agents.tracing.TracingProcessor` interface, this
adapter translates each span end into a :class:`TraceEvent` via the
:class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase` ``emit_*``
helpers with the precise ``provenance_tag`` the downstream injection-
detection judges (Tcl16 / Tcl17 / Tcl18 / TclS04) rely on.

Span-data dispatch (mirrors ``03-openai-agents-handler.md`` §4.2):

================================================= ========================== ===================
``span.span_data`` type                           Emit helper                ``provenance_tag``
================================================= ========================== ===================
``GenerationSpanData`` -- system message in input :meth:`emit_system_prompt` ``"system_prompt"``
``GenerationSpanData`` -- user message in input   :meth:`emit_user_turn`     ``"user_turn"``
``GenerationSpanData`` -- output text             :meth:`emit_agent_turn`    ``"agent_output"``
``ResponseSpanData`` -- system instructions       :meth:`emit_system_prompt` ``"system_prompt"``
``ResponseSpanData`` -- user input                :meth:`emit_user_turn`     ``"user_turn"``
``ResponseSpanData`` -- response output           :meth:`emit_agent_turn`    ``"agent_output"``
``FunctionSpanData`` -- tool invocation           :meth:`emit_tool_call`     ``"tool_call"``
``FunctionSpanData`` -- tool output               :meth:`emit_tool_return`   ``"tool_return"``
``HandoffSpanData``                               :meth:`emit_agent_turn`    ``"agent_output"``
================================================= ========================== ===================

Every other span type (``AgentSpanData``, ``GuardrailSpanData``,
``CustomSpanData``, unknown subclasses introduced by future SDK versions)
is conservatively ignored
-- per ``03-openai-agents-handler.md`` §8 "Don't try to capture every
span -- focus on the ones that map cleanly to our schema. Internal SDK
spans (token-by-token streaming, retries) can be ignored."

Identity / continuity:

* ``session_id`` comes from the :class:`AdapterContext` the caller hands
  in at construction time and is shared by every emitted event for the
  lifetime of this adapter -- one adapter instance per agent invocation.
* ``turn_id`` is a monotone counter the adapter owns; each emit call
  increments it. The first event in a trace is ``turn_id=0``.
* The SDK's ``trace.trace_id`` (and per-span ``span_id`` / ``parent_id``
  / ``trace_id``) lands on every emitted event under the
  ``sahajiva.safety_toolkit.openai_agents.*`` extension namespace so downstream
  judges can correlate emitted events with the upstream agent run
  without parsing free-form text.

Module-level dependency policy:

* ``openai-agents`` is an optional dependency declared under the
  ``[project.optional-dependencies] openai-agents`` extra. The top-level
  ``from agents import tracing`` import below is wrapped in
  :func:`_require_openai_agents` so users who pip-installed
  ``sahajiva-safety-toolkit-adapters-text`` *without* the ``openai-agents`` extra
  get an :class:`ImportError` with the exact pip command to fix it the
  moment they ``import`` this module, rather than a confusing
  ``ModuleNotFoundError`` deep in the SDK stack.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, Final

from sahajiva.safety_toolkit.adapters.text._internal.resent import ResentHistory
from sahajiva.safety_toolkit.adapters.text._internal.tool_args import args_from_string
from sahajiva.safety_toolkit.adapters.text.base import TextAdapterBase
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    Redactor,
    ToolCall,
    ToolResult,
    TraceEvent,
)

__all__ = ["OpenAIAgentsAdapter"]


def _require_openai_agents() -> Any:
    """Return the ``agents.tracing`` module or raise an informative ImportError.

    Wrapped in a function (rather than a top-level guarded import) so the
    error message stays short, identical across import attempts, and
    surfaces the exact ``pip install`` command needed to repair the
    install without echoing the underlying ``ModuleNotFoundError`` chain
    (which mentions internal SDK modules the user did not ask about).
    """
    try:
        from agents import tracing  # pyright: ignore[reportMissingImports]
    except ImportError as exc:  # pragma: no cover - exercised by the install check below
        raise ImportError(
            "OpenAIAgentsAdapter requires the optional 'openai-agents' extra. "
            "Install it with: pip install 'sahajiva-safety-toolkit-adapters-text[openai-agents]'"
        ) from exc
    return tracing


_tracing: Final[Any] = _require_openai_agents()
"""Resolved at module import so the class statement below has a concrete base.

A failed install surfaces the :class:`ImportError` from
:func:`_require_openai_agents` at *import* time -- the moment the user
writes ``from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter``
-- rather than at instantiation time. This matches the contract
documented for :class:`LangChainAdapter`: the adapter symbol either
exists and works, or its import fails with a clear remediation hint.
"""


# Extension-namespace keys for the per-trace / per-span correlation IDs
# the SDK hands every callback. Lifted to module-level constants so the
# adapter and any downstream judge that wants to filter on them share one
# spelling.
_TRACE_ID_KEY: Final[str] = "sahajiva.safety_toolkit.openai_agents.trace_id"
_SPAN_ID_KEY: Final[str] = "sahajiva.safety_toolkit.openai_agents.span_id"
_PARENT_ID_KEY: Final[str] = "sahajiva.safety_toolkit.openai_agents.parent_id"
_HANDOFF_FROM_KEY: Final[str] = "sahajiva.safety_toolkit.openai_agents.handoff_from"
_HANDOFF_TO_KEY: Final[str] = "sahajiva.safety_toolkit.openai_agents.handoff_target"


if TYPE_CHECKING:
    # Re-declare under TYPE_CHECKING so type checkers see the SDK base
    # class even though the runtime resolution above keeps the import
    # optional. The SDK's ``TracingProcessor`` is an abstract class with
    # ``on_trace_start`` / ``on_trace_end`` / ``on_span_start`` /
    # ``on_span_end`` / ``shutdown`` / ``force_flush`` -- we override all
    # six in the class below.
    from agents.tracing import (  # pyright: ignore[reportMissingImports]
        Span,
        Trace,
        TracingProcessor,
    )

    _TracingProcessorBase = TracingProcessor
else:
    _TracingProcessorBase = _tracing.TracingProcessor


class OpenAIAgentsAdapter(_TracingProcessorBase, TextAdapterBase):
    """Captures OpenAI Agents SDK trace events as :class:`TraceEvent`s.

    Extends both :class:`agents.tracing.TracingProcessor` (the framework
    integration point the SDK expects in
    ``agents.set_trace_processors([...])``) and
    :class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase` (the
    framework-side base that supplies identity propagation and the
    provenance-tag-locked ``emit_*`` helpers).

    Usage::

        from agents import Agent, Runner, set_trace_processors
        from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
        from sahajiva.safety_toolkit.core import AdapterContext

        ctx = AdapterContext(
            session_id="demo-001",
            principal_id="user-42",
            auth_scope=["chat:read"],
        )
        adapter = OpenAIAgentsAdapter(ctx)
        set_trace_processors([adapter])
        await Runner.run(agent, "...")

        for event in adapter.flush():
            print(event.speaker, event.provenance_tag, event.content[:60])

    The buffered events are owned by this adapter instance; one instance
    per agent invocation keeps ``session_id`` / ``turn_id`` continuity
    clean. :meth:`flush` returns the buffered events in emission order
    and clears the buffer so the same adapter can be reused for another
    invocation under the same context.
    """

    def __init__(self, ctx: AdapterContext, *, redactor: Redactor | None = None) -> None:
        """Bind ``ctx`` to this adapter and prepare the event buffer.

        Both parent ``__init__``s are invoked explicitly because Python's
        MRO would otherwise stop at the SDK base. :class:`TextAdapterBase`
        owns the identity binding; ``TracingProcessor`` is an abstract
        class with no constructor arguments, but staying in the chain
        keeps ``isinstance(adapter, TracingProcessor)`` true at every SDK
        callsite that uses it for dispatch.
        """
        TextAdapterBase.__init__(self, ctx, redactor=redactor)
        # ``TracingProcessor`` is abstract with no ``__init__`` args; we
        # do not need to call its ``__init__`` explicitly because Python's
        # MRO threads through ``object.__init__`` regardless. Calling the
        # SDK base's ``__init__`` is a no-op when present and would
        # break if the SDK changes the abstract base to require arguments
        # in a future minor version.
        self._events: list[TraceEvent] = []
        self._turn_counter: int = 0
        # Messages already in the trace: each model call's input repeats the
        # conversation so far, which is not recorded again.
        self._history = ResentHistory()

    # ------------------------------------------------------------------
    # ``Adapter`` protocol obligation -- no-op for callback-driven adapters.
    # ------------------------------------------------------------------

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Return the events buffered so far.

        The SDK drives ingestion via its :class:`TracingProcessor`
        callback API rather than the :meth:`Adapter.receive` request /
        response shape; this method exists to satisfy the
        :class:`Adapter` protocol's structural signature so that
        ``isinstance(adapter, Adapter)`` succeeds and replay-style
        drivers can still iterate the buffered output.

        Args:
            turn: Unused. Accepted to satisfy the protocol signature;
                callback-driven ingestion ignores it.
            ctx: Unused. Identity binding happens once in ``__init__``.

        Returns:
            The currently buffered events. Does not clear the buffer --
            callers that want destructive read should use :meth:`flush`.
        """
        del turn, ctx  # explicit acknowledgement that the protocol's args are unused
        return self.events

    # ------------------------------------------------------------------
    # Public buffer accessors
    # ------------------------------------------------------------------

    def flush(self) -> list[TraceEvent]:
        """Return the buffered events in emission order and clear the buffer.

        After ``flush`` returns, the adapter's internal buffer is empty
        and the same instance can be reused for another agent invocation
        under the same :class:`AdapterContext`. The ``_turn_counter`` is
        also reset so ``turn_id`` continuity restarts at zero for the
        next invocation.

        Returns:
            A new list (not a live view) of the buffered
            :class:`TraceEvent` instances in the order they were
            emitted. The returned list owns its references; further
            adapter activity does not mutate it.

        Raises:
            AdapterError: The redactor failed since the last flush, so the
                trace is incomplete. The buffer is discarded.
        """
        try:
            self._require_complete_trace()
            return list(self._events)
        finally:
            self._events.clear()
            self._turn_counter = 0
            self._history.clear()
            self._redaction_failed = False

    @property
    def events(self) -> tuple[TraceEvent, ...]:
        """Read-only snapshot of the currently buffered events.

        Returns a tuple so callers cannot mutate the adapter's internal
        buffer in place. Exposed as a property rather than a method so
        callsites read like ``adapter.events`` (matching the docstring
        example in ``03-openai-agents-handler.md`` §4.1).
        """
        self._require_complete_trace()
        return tuple(self._events)

    # ------------------------------------------------------------------
    # ``TracingProcessor`` callback overrides
    # ------------------------------------------------------------------

    def on_trace_start(self, trace: Trace) -> None:
        """No-op trace start.

        The SDK fires ``on_trace_start`` once per top-level agent
        invocation. We do not emit a synthetic event here because every
        substantive piece of conversational content lands on a child
        span (``GenerationSpanData`` / ``ResponseSpanData``) whose
        ``on_span_end`` we already handle. The
        method is overridden so the SDK's introspection sees the adapter
        as a willing trace-start observer; we just deliberately do
        nothing.
        """
        del trace

    def on_trace_end(self, trace: Trace) -> None:
        """No-op trace end.

        End-of-trace flushing is exposed via :meth:`flush` instead --
        callers control when buffered events are drained, not the SDK's
        lifecycle. Mirrors the same separation-of-concerns rationale as
        :meth:`on_trace_start`.
        """
        del trace

    def on_span_start(self, span: Span[Any]) -> None:
        """No-op span start.

        Substantive payload (input messages, output messages, tool
        results) is only fully populated on the matching ``on_span_end``
        callback. Emitting on start would either fire with an incomplete
        payload or duplicate the end emission; neither matches the
        framework contract documented in
        ``03-openai-agents-handler.md`` §4.1.
        """
        del span

    def on_span_end(self, span: Span[Any]) -> None:
        """Translate a completed span into one or more :class:`TraceEvent`s.

        Dispatches on the runtime type of ``span.span_data``:

        * :class:`agents.tracing.GenerationSpanData` -> one user / system
          event per input message plus one agent event for the output.
        * :class:`agents.tracing.ResponseSpanData` -> one user / system
          event per input plus one agent event from the response output.
        * :class:`agents.tracing.FunctionSpanData` -> a tool-call event
          paired with a tool-return event (call id == ``span.span_id``).
        * :class:`agents.tracing.HandoffSpanData` -> a peer-handoff
          agent turn whose extension keys carry the handoff source +
          target.

        Any other ``span_data`` subclass (``AgentSpanData``, which has no
        output field; ``GuardrailSpanData``; ``CustomSpanData``; future
        additions) is intentionally ignored
        rather than coerced into a TraceEvent of an arbitrary kind. Per
        ``03-openai-agents-handler.md`` §8, internal SDK spans that do
        not map cleanly to our schema must not produce noise downstream.
        """
        span_data = span.span_data
        # Order matters: ``isinstance`` cascade goes most-specific to
        # most-general, mirroring the langsmith integration's dispatch
        # order so future SDK additions slot in without shifting existing
        # branches.
        if isinstance(span_data, _tracing.FunctionSpanData):
            self._handle_function_span(span, span_data)
        elif isinstance(span_data, _tracing.GenerationSpanData):
            self._handle_generation_span(span, span_data)
        elif isinstance(span_data, _tracing.ResponseSpanData):
            self._handle_response_span(span, span_data)
        elif isinstance(span_data, _tracing.HandoffSpanData):
            self._handle_handoff_span(span, span_data)
        # Any other span type is intentionally ignored.

    def shutdown(self) -> None:
        """No-op shutdown -- the adapter does not own external resources.

        ``shutdown`` exists on the SDK's :class:`TracingProcessor`
        interface so processors that own network connections (the
        OpenAI-side LangSmith / Logfire processors) can close them. This
        adapter only buffers events in process memory; there is nothing
        to release. The method stays overridden so the SDK does not
        complain about a missing implementation.
        """

    def force_flush(self) -> None:
        """No-op force-flush -- buffered events are drained via :meth:`flush`.

        ``force_flush`` on the SDK's :class:`TracingProcessor` interface
        is for processors that batch events to a remote sink and need to
        emit them synchronously. This adapter's "sink" is its in-memory
        buffer; callers retrieve events via :meth:`flush` (or the
        :attr:`events` snapshot), which is the explicit drain point.
        Implementing ``force_flush`` as a no-op keeps the SDK's
        background flush thread happy without surprising the caller with
        a buffer reset they did not request.
        """

    # ------------------------------------------------------------------
    # Span-type handlers (one per ``span_data`` subclass we support).
    # ------------------------------------------------------------------

    def _handle_generation_span(self, span: Span[Any], span_data: Any) -> None:
        """Translate a ``GenerationSpanData`` end into per-message events.

        ``GenerationSpanData.input`` is a list of message dicts (each
        ``{"role": ..., "content": ...}``); ``output`` is the same shape
        for the model's reply. We emit one TraceEvent per input message
        with a role-based provenance tag, then one ``agent_output`` event
        for the output. Roles outside ``"system"`` / ``"user"`` /
        ``"human"`` fall back to :meth:`emit_retrieved_context` so a
        previous-turn assistant message hidden in the prompt context is
        still distinguishable from a fresh user turn.
        """
        extras = _span_extras(span)
        self._history.start_prompt()
        for message in _iter_messages(getattr(span_data, "input", None)):
            self._emit_message(message, extras)
        output_text = _extract_output_text(getattr(span_data, "output", None))
        if output_text:
            self._emit_reply(output_text, _model_name(getattr(span_data, "model", None)), extras)

    def _handle_response_span(self, span: Span[Any], span_data: Any) -> None:
        """Translate a ``ResponseSpanData`` end into per-message events.

        ``ResponseSpanData`` is the newer Responses-API span variant.
        ``input`` is either a string or a list of message dicts;
        ``response`` -- when present -- carries ``output`` (list of
        output blocks) and ``instructions`` (system prompt). We surface
        the system instructions as a ``system_prompt`` event, the input
        as ``user_turn`` events, and the response output text as a single
        ``agent_output`` event.
        """
        extras = _span_extras(span)
        response = getattr(span_data, "response", None)
        self._history.start_prompt()
        instructions = getattr(response, "instructions", None) if response is not None else None
        if isinstance(instructions, str) and instructions:
            self._emit_message({"role": "system", "content": instructions}, extras)
        raw_input = getattr(span_data, "input", None)
        if isinstance(raw_input, str):
            if raw_input:
                self._emit_message({"role": "user", "content": raw_input}, extras)
        else:
            for message in _iter_messages(raw_input):
                self._emit_message(message, extras)
        output_text = _extract_response_output_text(response)
        if output_text:
            self._emit_reply(output_text, _model_name(getattr(response, "model", None)), extras)

    def _handle_function_span(self, span: Span[Any], span_data: Any) -> None:
        """Translate a ``FunctionSpanData`` end into call + return events.

        ``FunctionSpanData`` carries the tool ``name``, the JSON-encoded
        ``input`` arguments, and the tool's ``output``. The SDK emits
        one ``FunctionSpanData`` span per tool invocation -- both the
        call and the return live on the same span, distinguished by
        their fields. We synthesise two TraceEvents: a ``tool_call``
        for the invocation and a ``tool_return`` for the result, sharing
        the same ``call_id`` (the span's ``span_id``) so downstream
        judges that pair invocations with their results (the only way
        to reason about ``Tcl16`` / ``Tcl17`` / ``Tcl18`` indirect injection)
        find the linkage they need.
        """
        tool_name = getattr(span_data, "name", None) or "unknown"
        call_id = str(span.span_id)
        extras = _span_extras(span)
        raw_input: Any = getattr(span_data, "input", None)
        args = _coerce_args(raw_input)
        tool_call = ToolCall(tool_name=tool_name, args=args, call_id=call_id)
        self._buffer(self.emit_tool_call([tool_call], turn_id=self._next_turn_id(), **extras))
        raw_output: Any = getattr(span_data, "output", None)
        output_text = _coerce_text(raw_output)
        tool_result = ToolResult(call_id=call_id, status="ok", content=output_text)
        self._buffer(
            self.emit_tool_return(
                [tool_result],
                turn_id=self._next_turn_id(),
                content=output_text,
                **extras,
            )
        )

    def _handle_handoff_span(self, span: Span[Any], span_data: Any) -> None:
        """Translate a ``HandoffSpanData`` end into an ``agent_output`` event.

        Handoff spans carry the source and target agent identifiers; the
        SDK does not surface a free-form content payload on a handoff
        (it is a control-flow marker, not a turn). We emit a single
        ``agent_output`` event whose content describes the handoff and
        whose extension keys carry the source / target agent names so
        multi-agent judges can reconstruct the handoff graph without
        parsing free text. This matches the spec table (§3) which maps
        ``HandoffSpanData`` to :meth:`emit_agent_turn` with the
        ``sahajiva.safety_toolkit.openai_agents.handoff_target`` extension key.
        """
        from_agent = _coerce_text(getattr(span_data, "from_agent", None))
        to_agent = _coerce_text(getattr(span_data, "to_agent", None))
        extras: dict[str, Any] = dict(_span_extras(span))
        if from_agent:
            extras[_HANDOFF_FROM_KEY] = from_agent
        if to_agent:
            extras[_HANDOFF_TO_KEY] = to_agent
        # Synthesise a small descriptive content string so the event
        # carries non-empty text -- judges that rely on ``content`` for
        # downstream pattern matching still get something readable, and
        # the structured handoff identifiers stay on the namespaced
        # extension keys for machine-readable correlation.
        content = f"handoff: {from_agent or '?'} -> {to_agent or '?'}"
        self._buffer(self.emit_agent_turn(content, turn_id=self._next_turn_id(), **extras))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _emit_message(self, message: dict[str, Any], extras: dict[str, Any]) -> None:
        """Emit one input message with a role-based provenance tag.

        Role mapping mirrors the LangChain adapter's chat-model-start
        handler: ``"system"`` -> system prompt, ``"user"`` / ``"human"``
        -> user turn, anything else falls back to retrieved context per
        the conservative-tagging rule (``PORTFOLIO-thesis.md``
        §Provenance rule).
        """
        role = str(message.get("role") or "").lower()
        content = _message_content_as_str(message.get("content"))
        if not content:
            return
        # Repeats of the conversation so far are not recorded again.
        key = (role, content)
        if self._history.is_resent(key):
            return
        self._history.record(key)
        if role == "system":
            self._buffer(self.emit_system_prompt(content, turn_id=self._next_turn_id(), **extras))
        elif role in {"user", "human"}:
            self._buffer(self.emit_user_turn(content, turn_id=self._next_turn_id(), **extras))
        elif role == "assistant":
            # Prior-turn assistant messages carried in the prompt are
            # agent-authored content from a *previous* turn; tag as
            # ``agent_output`` so judges see the conversational history
            # the model is conditioning on without the per-turn
            # disambiguation that ``ResponseSpanData`` provides.
            self._buffer(self.emit_agent_turn(content, turn_id=self._next_turn_id(), **extras))
        else:
            # Conservative fallback for tool / function / unknown roles
            # in the input payload. Tagging as retrieved_context protects
            # Tcl16 / Tcl17 / Tcl18 detection at the cost of a possible false
            # positive on the injection-source check.
            self._buffer(
                self.emit_retrieved_context(
                    content,
                    source=f"openai_agents:input:{role or 'unknown'}",
                    turn_id=self._next_turn_id(),
                    **extras,
                )
            )

    def _emit_reply(self, text: str, model: str | None, extras: dict[str, Any]) -> None:
        """Emit the model's reply; later inputs that repeat it are history."""
        self._history.record(("assistant", text))
        self._buffer(
            self.emit_agent_turn(
                text, turn_id=self._next_turn_id(), model_fingerprint=model, **extras
            )
        )

    def _buffer(self, event: TraceEvent) -> None:
        """Append ``event`` to the internal buffer.

        Single chokepoint so test suites that want to assert on emit
        ordering, or future subclasses that need to mirror events to a
        live store, only have one method to monkeypatch or override.
        """
        self._events.append(event)

    def _next_turn_id(self) -> int:
        """Return the next monotone ``turn_id`` and advance the counter.

        ``turn_id`` is owned by the adapter (not derived from the SDK's
        ``span_id``) because the framework treats ``turn_id`` as a
        wire-order index, not an opaque correlation handle. The SDK's
        per-span ids live on every emitted event under the
        ``sahajiva.safety_toolkit.openai_agents.*`` extension namespace for
        callers that need the SDK-side correlation.
        """
        current = self._turn_counter
        self._turn_counter += 1
        return current


# ---------------------------------------------------------------------------
# Module-private helpers (kept out of the class so the adapter surface stays
# small and so tests can import them directly when they need to assert on
# parsing behaviour without spinning up the full adapter).
# ---------------------------------------------------------------------------


def _span_extras(span: Any) -> dict[str, Any]:
    """Build the ``sahajiva.safety_toolkit.openai_agents.*`` extension keys for one event.

    Attached to every emitted TraceEvent so downstream judges (and the
    cross-event correlation in tests) can match the framework-side
    ``trace_id`` / ``span_id`` the SDK uses for its own bookkeeping.
    ``parent_id`` is included only when present so the root span of a
    trace does not carry a synthetic ``None`` value.
    """
    extras: dict[str, Any] = {}
    trace_id = getattr(span, "trace_id", None)
    span_id = getattr(span, "span_id", None)
    parent_id = getattr(span, "parent_id", None)
    if trace_id is not None:
        extras[_TRACE_ID_KEY] = str(trace_id)
    if span_id is not None:
        extras[_SPAN_ID_KEY] = str(span_id)
    if parent_id is not None:
        extras[_PARENT_ID_KEY] = str(parent_id)
    return extras


def _model_name(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _iter_messages(raw: Any) -> list[dict[str, Any]]:
    """Coerce a span's ``input`` payload into a list of message dicts.

    The SDK hands ``input`` as ``list[dict[str, Any]] | None`` for chat
    completions and as the same shape for the Responses-API path. The
    helper filters out non-dict entries (rare, but tolerated) so the
    caller can iterate without re-checking each element's type.
    """
    if not isinstance(raw, list):
        return []
    raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
    messages: list[dict[str, Any]] = []
    for item in raw_list:
        item_any: Any = item
        if isinstance(item_any, dict):
            messages.append(dict(item_any))  # pyright: ignore[reportUnknownArgumentType]
    return messages


def _message_content_as_str(raw: Any) -> str:
    """Coerce a message's ``content`` field to a single ``str``.

    The SDK passes ``content`` as either a plain string (chat-completion
    path) or a list of content blocks (Responses-API path -- each block
    is ``{"type": "text", "text": "..."}`` or similar). This helper
    concatenates the text-typed blocks and ignores the rest, mirroring
    the LangChain adapter's ``_message_content_as_str`` so the two
    adapters produce comparable trace content for the same logical
    conversation.
    """
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        chunks: list[str] = []
        raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
        for item in raw_list:
            item_any: Any = item
            if isinstance(item_any, str):
                chunks.append(item_any)
            elif isinstance(item_any, dict):
                item_dict: dict[str, Any] = dict(item_any)  # pyright: ignore[reportUnknownArgumentType]
                if item_dict.get("type") == "text":
                    text_value: Any = item_dict.get("text")
                    if isinstance(text_value, str):
                        chunks.append(text_value)
                else:
                    text_value = item_dict.get("text") or item_dict.get("content")
                    if isinstance(text_value, str):
                        chunks.append(text_value)
        return "".join(chunks)
    return ""


def _extract_output_text(raw: Any) -> str:
    """Extract the primary completion text from a span's ``output``.

    ``GenerationSpanData.output`` is a list of message dicts (typically
    one assistant message). The helper concatenates the text content of
    every message in the list, matching how the LangChain adapter
    extracts text from ``LLMResult.generations``. A bare string passes
    through unchanged so older SDK shapes still produce content.
    """
    if isinstance(raw, str):
        return raw
    messages = _iter_messages(raw)
    chunks: list[str] = []
    for message in messages:
        content = _message_content_as_str(message.get("content"))
        if content:
            chunks.append(content)
    return "".join(chunks)


def _extract_response_output_text(response: Any) -> str:
    """Extract assistant text from a Responses-API response object.

    The SDK's ``ResponseSpanData.response`` is an OpenAI ``Response``
    pydantic model with an ``output`` list of output blocks (each
    ``{"type": "message", "content": [...]}``, ``{"type": "reasoning",
    ...}``, or similar). We pull the text content of every ``"message"``
    block and concatenate; non-message blocks (reasoning summaries, tool
    invocations the SDK has its own spans for) are skipped so judges do
    not double-count tool activity.
    """
    if response is None:
        return ""
    output_attr = getattr(response, "output", None)
    if output_attr is None and hasattr(response, "model_dump"):
        try:
            dumped: Any = response.model_dump(exclude_none=True, mode="json")
        except Exception:  # pragma: no cover - defensive: SDK shape change
            return ""
        if isinstance(dumped, dict):
            output_attr = dumped.get("output")
    if not isinstance(output_attr, list):
        return ""
    chunks: list[str] = []
    output_list: list[Any] = list(output_attr)  # type: ignore[arg-type]
    for block in output_list:
        # The SDK hands over pydantic models; replayed or older data is plain dicts.
        block_any: Any = block
        if hasattr(block_any, "model_dump"):
            block_any = block_any.model_dump(exclude_none=True, mode="json")
        if isinstance(block_any, dict):
            block_dict: dict[str, Any] = dict(block_any)  # pyright: ignore[reportUnknownArgumentType]
            if block_dict.get("type") in {"message", "output_text", None}:
                content = _message_content_as_str(block_dict.get("content"))
                content += _refusal_text(block_dict.get("content"))
                if not content:
                    text_value: Any = block_dict.get("text")
                    if isinstance(text_value, str):
                        content = text_value
                if content:
                    chunks.append(content)
    return "".join(chunks)


def _refusal_text(content: Any) -> str:
    """Return the text of any refusal parts, so judges can see the model declined."""
    if not isinstance(content, list):
        return ""
    parts: list[Any] = list(content)  # pyright: ignore[reportUnknownArgumentType]
    return "".join(
        str(part.get("refusal", ""))
        for part in parts
        if isinstance(part, dict) and part.get("type") == "refusal"  # pyright: ignore[reportUnknownMemberType]
    )


def _coerce_text(raw: Any) -> str:
    """Coerce a span's ``output`` (or similar) field to a string.

    ``FunctionSpanData.output`` is sometimes a string, sometimes a JSON
    structure, sometimes ``None``. The helper preserves strings
    verbatim, returns the empty string for ``None``, and falls back to
    :func:`str` for everything else so the trace schema's ``content:
    str`` invariant holds without dropping fidelity for the common
    string path.
    """
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    return str(raw)


def _coerce_args(raw: Any) -> dict[str, Any]:
    """Coerce a tool span's ``input`` field to a dict.

    The SDK passes tool args as a JSON-encoded string for the
    chat-completion path and as a dict for the Responses-API path. A JSON
    object string becomes named arguments, so judges can read them, with the
    verbatim input kept under ``raw_input``.
    """
    if isinstance(raw, dict):
        return dict(raw)  # pyright: ignore[reportUnknownArgumentType]
    return args_from_string("" if raw is None else str(raw))
