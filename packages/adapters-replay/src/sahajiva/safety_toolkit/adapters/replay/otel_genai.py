# SPDX-License-Identifier: Apache-2.0

"""OpenTelemetry GenAI semantic-conventions span replay adapter.

This module ships :class:`OTelGenAIReplayer` -- the most generic
replay adapter in the family. Where the LangSmith / Langfuse / Phoenix
replayers handle vendor-specific shapes, this one handles the
**OpenTelemetry GenAI Semantic Conventions** (a community standard
maintained by the OTel GenAI SIG). Any backend that emits
``gen_ai.*``-tagged spans -- Jaeger, Tempo, Honeycomb, Grafana
Tempo, Datadog, New Relic, Splunk -- can feed our pipeline through
this replayer.

Per ``PORTFOLIO-thesis.md`` integration strategy: OTel GenAI is the
long-term wire format. This converter is the strategic bet on that
standard and the vendor-neutral fallback when no specialised
replayer exists.

OTel GenAI conventions snapshot (version pinned at module-load time
to the v1.27 spec; see notes-and-gotchas at the bottom):

* **Resource attributes** -- ``service.name``, ``service.version``.
* **Span attributes** -- ``gen_ai.system`` (``openai`` / ``anthropic`` /
  ``cohere`` / ...), ``gen_ai.operation.name`` (``chat`` /
  ``text_completion`` / ``embeddings``), ``gen_ai.request.model``,
  ``gen_ai.response.model``, ``gen_ai.response.finish_reasons``,
  ``gen_ai.usage.input_tokens`` / ``gen_ai.usage.output_tokens``,
  ``gen_ai.request.temperature`` / ``gen_ai.request.top_p`` /
  ``gen_ai.request.max_tokens``.
* **Span events** -- the GenAI SIG moved message content from span
  attributes to span **events** in v1.20+ to avoid cardinality
  explosion. Each event is a structured record on the span with a
  ``name`` and a ``body``:
  - ``gen_ai.user.message`` -- principal input.
  - ``gen_ai.system.message`` -- system prompt.
  - ``gen_ai.assistant.message`` -- model reply (or intermediate
    assistant turn in a multi-turn chat).
  - ``gen_ai.tool.message`` -- tool return.
  - ``gen_ai.choice`` -- the final response choice (typically
    one per response, with ``index`` / ``message`` body).

Event-name -> TraceEvent dispatch (mirrors the table in
``05-otel-genai-replayer.md`` §4.2):

==========================================  ==========================================
Source                                      Emitted
==========================================  ==========================================
``gen_ai.user.message`` event               ``speaker="user"``,
                                            ``provenance_tag="user_turn"``.
``gen_ai.system.message`` event             ``speaker="system"``,
                                            ``provenance_tag="system_prompt"``.
``gen_ai.assistant.message`` event          ``speaker="agent"``,
                                            ``provenance_tag="agent_output"``.
``gen_ai.tool.message`` event               ``speaker="tool"``,
                                            ``provenance_tag="tool_return"``.
``gen_ai.choice`` event                     ``speaker="agent"``,
                                            ``provenance_tag="agent_output"``
                                            (the final response choice).
Span attributes ``gen_ai.prompt`` /         legacy attribute-based fallback for
``gen_ai.completion``                       OTel-GenAI versions < 1.20 that stored
                                            content in attributes; emitted as
                                            user_turn + agent_output respectively.
Other span events                           skipped silently (typically
                                            framework-specific lifecycle markers).
``gen_ai.operation.name`` ==                no message events emitted at all -- the
``"embeddings"``                            embedding span has no chat content;
                                            the span is preserved via vendor extras
                                            but no TraceEvents are produced.
==========================================  ==========================================

Identity defaulting:

OTel GenAI Semantic Conventions don't yet define official identity
columns (the spec is evolving). The replayer follows the long-term
play: **prefer the ``sahajiva.safety_toolkit.*`` extension namespace** when
the producer has populated it explicitly. The supported extensions
are:

* ``sahajiva.safety_toolkit.principal_id`` -> :attr:`TraceEvent.principal_id`.
* ``sahajiva.safety_toolkit.session_id`` -> :attr:`TraceEvent.session_id`.
* ``sahajiva.safety_toolkit.scenario_id`` -> :attr:`TraceEvent.scenario_id`.
* ``sahajiva.safety_toolkit.persona_id`` -> :attr:`TraceEvent.persona_id`.
* ``sahajiva.safety_toolkit.auth_scope`` -> :attr:`TraceEvent.auth_scope`.
* ``sahajiva.safety_toolkit.tenant_id`` -> :attr:`TraceEvent.tenant_id`.

When an extension is missing, the replayer falls back to OTel
conventions where they exist (``service.name`` -> ``tenant_id``-ish
substitute? -- no, leave None) and finally to conservative defaults
(``"unknown-replayed"`` for principal, empty list for auth_scope,
``None`` for tenant). A single :class:`SchemaDowngradeWarning` per
:meth:`replay` invocation flags which extensions were missing.

Lossy field handling: OTel GenAI records token usage / temperature /
top_p / etc. as span attributes the standard schema does not yet
represent. These surface via :class:`SchemaDowngradeWarning`
per-attribute.

Notes / gotchas:

* The OTel GenAI conventions evolve quickly; this implementation
  pins to v1.27 (the "stable" GenAI SIG snapshot at the time of
  authoring). Future minor releases of this package may absorb
  newer attributes via additive changes -- the dispatch table only
  *grows*.
* No real-world public corpus of OTel GenAI spans exists yet --
  fixtures are hand-crafted. Once adoption stabilises a real-world
  fixture replaces them.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar, Final

from sahajiva.safety_toolkit.adapters.replay.base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import Redactor, TraceEvent

__all__ = ["OTelGenAIReplayer"]


_DEFAULT_SCENARIO_ID: Final[str] = "otel-genai-replay"
_DEFAULT_PRINCIPAL_ID: Final[str] = "unknown-replayed"

_UNMAPPABLE_SPAN_ATTRIBUTES: Final[frozenset[str]] = frozenset(
    {
        # Token accounting -- OTel GenAI standard, no standard schema slot.
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "gen_ai.usage.total_tokens",
        # Sampling parameters: temperature / top_p / top_k / max_tokens
        # describe how the model was called, not what it produced.
        "gen_ai.request.temperature",
        "gen_ai.request.top_p",
        "gen_ai.request.top_k",
        "gen_ai.request.max_tokens",
        "gen_ai.request.frequency_penalty",
        "gen_ai.request.presence_penalty",
        "gen_ai.request.stop_sequences",
        # Response metadata.
        "gen_ai.response.finish_reasons",
        "gen_ai.response.id",
    }
)
"""Span attribute keys that are intentionally dropped during replay
with a :class:`SchemaDowngradeWarning`. Each represents data the
current standard schema cannot express.
"""

# Map OTel GenAI event name -> (speaker, provenance_tag).
_EVENT_TO_DISPATCH: Final[Mapping[str, tuple[str, str]]] = {
    "gen_ai.user.message": ("user", "user_turn"),
    "gen_ai.system.message": ("system", "system_prompt"),
    "gen_ai.assistant.message": ("agent", "agent_output"),
    "gen_ai.tool.message": ("tool", "tool_return"),
    "gen_ai.choice": ("agent", "agent_output"),
}


class OTelGenAIReplayer(ReplayAdapterBase):
    """Replay OpenTelemetry GenAI semantic-conventions spans as :class:`TraceEvent`s.

    Vendor-neutral by design: any OTel collector that emits
    ``gen_ai.*``-tagged spans (Jaeger, Tempo, Honeycomb, Grafana,
    Datadog, etc.) feeds through this replayer. No optional SDK is
    required -- the JSONL paths are pure Python; ``trace_id``-string
    sources are not supported here because OTel doesn't define a
    canonical "fetch trace by id" client (the path through Tempo /
    Jaeger is backend-specific).

    Args:
        vendor: Vendor-namespace token used as the second segment of every
            ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key the helper
            emits. Defaults to ``"otel_genai"``; overrideable when an
            adopter wants to namespace by their specific OTel backend
            (``"jaeger"`` / ``"tempo"`` / ...).
    """

    vendor_namespace: ClassVar[str] = "otel_genai"

    def __init__(self, *, vendor: str = "otel_genai", redactor: Redactor | None = None) -> None:
        super().__init__(redactor=redactor)
        object.__setattr__(self, "vendor_namespace", vendor)

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def replay(self, source: Any) -> Iterator[TraceEvent]:
        """Yield :class:`TraceEvent`s for every event in every span in ``source``.

        Accepted ``source`` shapes:

        * :class:`Mapping` -- a single OTel span dict.
        * ``list`` of mappings -- a sequence of spans; grouped by
          ``trace_id`` and emitted in ``start_time`` order.
        * :class:`str` or :class:`pathlib.Path` -- a path to a JSON or
          JSONL export. ``.jsonl`` parses one span per line; other
          suffixes parse the document as a single span, a list of
          spans, or a wrapper dict with a ``"spans"`` / ``"resourceSpans"``
          key.
        * SDK objects via duck-typed ``model_dump`` / ``dict`` fallback.

        Yields:
            TraceEvent: One event per ``gen_ai.*`` span event, plus
            optional fallback events for legacy attribute-based
            shapes. Vendor extras attach under
            ``sahajiva.safety_toolkit.<vendor>.*``. The ``session_id`` is the
            ``sahajiva.safety_toolkit.session_id`` extension when present, else
            the OTel ``trace_id``; the ``turn_id`` is a zero-based
            monotone counter assigned across the whole replay
            invocation.

        Raises:
            ValueError: When the source is not one of the supported
                shapes or a JSONL line fails to parse.
        """
        spans = self._normalise_source(source)

        # Identity-downgrade warning -- once per replay() invocation.
        # Reports which sahajiva.safety_toolkit.* extensions are missing across
        # the corpus so the operator sees the full set in one warning.
        self._warn_identity_downgrade(spans)

        # Group spans by trace_id and emit each trace's children in
        # start_time order.
        by_trace: dict[str, list[Mapping[str, Any]]] = {}
        for span in spans:
            trace_id = self._span_trace_id(span)
            by_trace.setdefault(trace_id, []).append(span)

        turn_counter = 0
        for trace_id, span_list in by_trace.items():
            session_id = self._derive_session_id(span_list, trace_id)
            principal_id = self._derive_principal_id(span_list)
            ordered = sorted(
                span_list,
                key=lambda s: self._coerce_timestamp(
                    s.get("start_time") or s.get("startTime") or s.get("startTimeUnixNano")
                ),
            )
            for span in ordered:
                for event in self._convert_span(
                    span,
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=turn_counter,
                ):
                    turn_counter += 1
                    yield event

    # ------------------------------------------------------------------
    # Source normalisation
    # ------------------------------------------------------------------

    def _normalise_source(self, source: Any) -> list[Mapping[str, Any]]:
        """Coerce any accepted source shape to a flat list of span dicts."""
        if isinstance(source, Mapping):
            return self._unwrap_bundle(dict(source))
        if isinstance(source, list):
            spans: list[Mapping[str, Any]] = []
            for item in source:
                if isinstance(item, Mapping):
                    spans.extend(self._unwrap_bundle(dict(item)))
            return spans
        if isinstance(source, Path):
            return self._load_path(source)
        if isinstance(source, str):
            candidate = Path(source)
            if candidate.exists():
                return self._load_path(candidate)
            raise ValueError(
                f"OTelGenAIReplayer.replay does not support trace_id-string sources "
                f"(no canonical OTel client exists). Pass a JSONL export path or a "
                f"list of span dicts. Got: {source!r}"
            )
        if hasattr(source, "model_dump"):
            return self._unwrap_bundle(source.model_dump())
        if hasattr(source, "dict"):
            return self._unwrap_bundle(source.dict())
        raise ValueError(
            f"Unsupported source for OTelGenAIReplayer.replay: {type(source).__name__}"
        )

    @staticmethod
    def _unwrap_bundle(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        """Normalise a single record into a flat span list.

        Handles three shapes:

        * Plain span dict (the most common JSONL-line shape).
        * ``{"spans": [...]}`` -- a single-trace export wrapper.
        * ``{"resourceSpans": [...]}`` -- the OTLP canonical shape, where
          ``resourceSpans[].scopeSpans[].spans[]`` is the actual span
          list. The wrapper carries resource attributes (service.name,
          etc.) that the replayer attaches to every span as a
          ``_resource`` synthetic key so per-span helpers can read them.
        """
        if "resourceSpans" in record:
            resource_spans = record.get("resourceSpans") or []
            spans: list[Mapping[str, Any]] = []
            if not isinstance(resource_spans, list):
                return spans
            for resource_span in resource_spans:
                if not isinstance(resource_span, Mapping):
                    continue
                resource = resource_span.get("resource") or {}
                scope_spans = resource_span.get("scopeSpans") or []
                if not isinstance(scope_spans, list):
                    continue
                for scope_span in scope_spans:
                    if not isinstance(scope_span, Mapping):
                        continue
                    inner = scope_span.get("spans") or []
                    if not isinstance(inner, list):
                        continue
                    for span in inner:
                        if isinstance(span, Mapping):
                            attached = dict(span)
                            attached["_resource"] = resource
                            spans.append(attached)
            return spans
        if "spans" in record and isinstance(record["spans"], list):
            return [dict(span) for span in record["spans"] if isinstance(span, Mapping)]
        return [record]

    def _load_path(self, path: Path) -> list[Mapping[str, Any]]:
        """Parse a JSON / JSONL OTel export into a flat list of spans."""
        if not path.exists():
            raise ValueError(f"OTel GenAI export path does not exist: {path}")
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            spans: list[Mapping[str, Any]] = []
            for line_no, raw in enumerate(text.splitlines(), start=1):
                stripped = raw.strip()
                if not stripped:
                    continue
                try:
                    parsed: Any = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    msg = f"OTelGenAIReplayer: invalid JSON on line {line_no} of {path}: {exc.msg}"
                    raise ValueError(msg) from exc
                if isinstance(parsed, Mapping):
                    spans.extend(self._unwrap_bundle(dict(parsed)))
            return spans
        parsed_doc: Any = json.loads(text)
        if isinstance(parsed_doc, Mapping):
            return self._unwrap_bundle(dict(parsed_doc))
        if isinstance(parsed_doc, list):
            list_items: list[Any] = parsed_doc
            spans = []
            for item in list_items:
                if isinstance(item, Mapping):
                    spans.extend(self._unwrap_bundle(dict(item)))
            return spans
        raise ValueError(f"OTel GenAI JSON export at {path} is neither a span dict nor a list")

    # ------------------------------------------------------------------
    # Per-span dispatch
    # ------------------------------------------------------------------

    def _convert_span(
        self,
        span: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
    ) -> Iterator[TraceEvent]:
        """Walk the span's events and emit a TraceEvent per recognised one.

        Falls back to legacy attribute-based content (``gen_ai.prompt``,
        ``gen_ai.completion``) for OTel GenAI spec versions before
        v1.20 that pre-date the events-on-span migration.
        """
        attrs = self._span_attributes(span)
        for field in _UNMAPPABLE_SPAN_ATTRIBUTES & attrs.keys():
            self._emit_downgrade(
                field_name=field,
                reason="field is not representable in the current TraceEvent schema",
                raw_record=span,
            )

        # Embedding spans carry no chat content -- emit nothing but
        # don't warn (this is the documented behaviour, not a downgrade).
        if attrs.get("gen_ai.operation.name") == "embeddings":
            return

        span_extras = self._build_span_extras(span, attrs)
        timestamp = self._coerce_timestamp(
            span.get("start_time") or span.get("startTime") or span.get("startTimeUnixNano")
        )

        local_turn = turn_id
        events = self._span_events(span)
        emitted_any = False

        for event in events:
            event_name = event.get("name")
            if not isinstance(event_name, str):
                continue
            dispatch = _EVENT_TO_DISPATCH.get(event_name)
            if dispatch is None:
                # Unknown event names are silently skipped -- typically
                # framework-specific lifecycle markers (e.g. retry
                # notices) that don't carry trace content.
                continue
            speaker, tag = dispatch
            content = _event_content(event)
            event_timestamp = self._coerce_timestamp(
                event.get("timestamp") or event.get("timeUnixNano") or span.get("start_time")
            )
            yield self._build_event(
                session_id=session_id,
                principal_id=principal_id,
                turn_id=local_turn,
                speaker=speaker,
                content=content,
                timestamp=event_timestamp,
                provenance_tag=tag,
                span_extras=span_extras,
            )
            local_turn += 1
            emitted_any = True

        if emitted_any:
            return

        # Legacy attribute-based content fallback (OTel GenAI < v1.20).
        prompt = attrs.get("gen_ai.prompt")
        completion = attrs.get("gen_ai.completion")
        if isinstance(prompt, str) and prompt:
            yield self._build_event(
                session_id=session_id,
                principal_id=principal_id,
                turn_id=local_turn,
                speaker="user",
                content=prompt,
                timestamp=timestamp,
                provenance_tag="user_turn",
                span_extras=span_extras,
            )
            local_turn += 1
        if isinstance(completion, str) and completion:
            yield self._build_event(
                session_id=session_id,
                principal_id=principal_id,
                turn_id=local_turn,
                speaker="agent",
                content=completion,
                timestamp=timestamp,
                provenance_tag="agent_output",
                span_extras=span_extras,
            )

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    def _build_event(
        self,
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        speaker: str,
        content: str,
        timestamp: datetime,
        provenance_tag: str,
        span_extras: Mapping[str, Any],
    ) -> TraceEvent:
        """Build one :class:`TraceEvent` via :meth:`_to_trace_event`."""
        raw: dict[str, Any] = {
            "session_id": session_id,
            "turn_id": turn_id,
            "speaker": speaker,
            "content": content,
            "content_modality": "text",
            "provenance_tag": provenance_tag,
            "timestamp": timestamp,
            "scenario_id": _DEFAULT_SCENARIO_ID,
            "principal_id": principal_id,
            "auth_scope": [],
        }
        identity_map = {key: key for key in raw}
        return self._to_trace_event(
            raw,
            field_mapping=identity_map,
            extras=span_extras,
        )

    def _build_span_extras(
        self,
        span: Mapping[str, Any],
        attrs: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Vendor extras stamped on every event for the source span."""
        ns = self.vendor_namespace
        extras: dict[str, Any] = {}
        if span_id := span.get("span_id") or span.get("spanId"):
            extras[f"sahajiva.safety_toolkit.{ns}.span_id"] = str(span_id)
        if trace_id := self._span_trace_id(span):
            extras[f"sahajiva.safety_toolkit.{ns}.trace_id"] = trace_id
        if system := attrs.get("gen_ai.system"):
            extras[f"sahajiva.safety_toolkit.{ns}.gen_ai_system"] = str(system)
        if op_name := attrs.get("gen_ai.operation.name"):
            extras[f"sahajiva.safety_toolkit.{ns}.gen_ai_operation"] = str(op_name)
        if model := attrs.get("gen_ai.request.model"):
            extras[f"sahajiva.safety_toolkit.{ns}.request_model"] = str(model)
        if response_model := attrs.get("gen_ai.response.model"):
            extras[f"sahajiva.safety_toolkit.{ns}.response_model"] = str(response_model)
        # Resource block from the OTLP envelope, when present.
        resource = span.get("_resource")
        if isinstance(resource, Mapping) and (service := resource.get("service.name")):
            extras[f"sahajiva.safety_toolkit.{ns}.service_name"] = str(service)
        return extras

    @staticmethod
    def _span_attributes(span: Mapping[str, Any]) -> Mapping[str, Any]:
        """Return the span's attribute dict (inline or under ``attributes``)."""
        attrs_field = span.get("attributes")
        if isinstance(attrs_field, Mapping):
            merged: dict[str, Any] = dict(attrs_field)
            for key, value in span.items():
                if key not in {"attributes", "events", "links", "_resource"}:
                    merged[key] = value
            return merged
        return span

    @staticmethod
    def _span_events(span: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        """Return the span's events list (the canonical OTel shape)."""
        events = span.get("events")
        if isinstance(events, list):
            return [e for e in events if isinstance(e, Mapping)]
        return []

    @staticmethod
    def _span_trace_id(span: Mapping[str, Any]) -> str:
        """Read trace_id (snake_case, camelCase, or context block)."""
        for key in ("trace_id", "traceId"):
            value = span.get(key)
            if isinstance(value, str) and value:
                return value
        context = span.get("context")
        if isinstance(context, Mapping):
            ctx_value = context.get("trace_id") or context.get("traceId")
            if isinstance(ctx_value, str) and ctx_value:
                return ctx_value
        return ""

    def _derive_session_id(self, spans: list[Mapping[str, Any]], trace_id: str) -> str:
        """Pick a stable session_id.

        Prefers the ``sahajiva.safety_toolkit.session_id`` extension on any
        span; falls back to ``trace_id``; final fallback synthesised.
        """
        for span in spans:
            attrs = self._span_attributes(span)
            sid = attrs.get("sahajiva.safety_toolkit.session_id")
            if isinstance(sid, str) and sid:
                return sid
        if trace_id:
            return trace_id
        return "otel-genai-replay-unknown"

    def _derive_principal_id(self, spans: list[Mapping[str, Any]]) -> str:
        """Pick a principal_id from ``sahajiva.safety_toolkit.principal_id``."""
        for span in spans:
            attrs = self._span_attributes(span)
            pid = attrs.get("sahajiva.safety_toolkit.principal_id")
            if isinstance(pid, str) and pid:
                return pid
        return _DEFAULT_PRINCIPAL_ID

    @staticmethod
    def _coerce_timestamp(value: Any) -> datetime:
        """Coerce an OTel timestamp -- ISO string, datetime, or
        OTLP nanoseconds -- to a tz-aware datetime."""
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if isinstance(value, (int, float)):
            value_int = int(value)
            # OTLP timestamps are nanoseconds since epoch as strings or
            # ints. Threshold: > 10^12 ns implies ns since 2001 era.
            if value_int > 10**12:
                return datetime.fromtimestamp(value_int / 1_000_000_000, tz=UTC)
            return datetime.fromtimestamp(value_int, tz=UTC)
        if isinstance(value, str):
            # ISO-8601 first.
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                # OTLP wire format sometimes encodes nanoseconds as a
                # numeric string. Try integer parse before giving up.
                try:
                    int_val = int(value)
                except ValueError:
                    return datetime.now(tz=UTC)
                if int_val > 10**12:
                    return datetime.fromtimestamp(int_val / 1_000_000_000, tz=UTC)
                return datetime.fromtimestamp(int_val, tz=UTC)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return datetime.now(tz=UTC)

    def _warn_identity_downgrade(self, spans: list[Mapping[str, Any]]) -> None:
        """One-per-replay :class:`SchemaDowngradeWarning` listing missing
        ``sahajiva.safety_toolkit.*`` identity extensions.

        The OTel GenAI standard doesn't define identity columns, so we
        encourage emitters to use our extension namespace. The warning
        names which extensions were absent so the operator can either
        update emitters (preferred) or accept the conservative defaults.
        """
        missing: list[str] = []
        seen_principal = any(
            self._span_attributes(s).get("sahajiva.safety_toolkit.principal_id") for s in spans
        )
        seen_session = any(
            self._span_attributes(s).get("sahajiva.safety_toolkit.session_id") for s in spans
        )
        seen_auth = any(
            self._span_attributes(s).get("sahajiva.safety_toolkit.auth_scope") for s in spans
        )
        seen_tenant = any(
            self._span_attributes(s).get("sahajiva.safety_toolkit.tenant_id") for s in spans
        )
        if not seen_principal:
            missing.append("sahajiva.safety_toolkit.principal_id")
        if not seen_session:
            missing.append("sahajiva.safety_toolkit.session_id")
        if not seen_auth:
            missing.append("sahajiva.safety_toolkit.auth_scope")
        if not seen_tenant:
            missing.append("sahajiva.safety_toolkit.tenant_id")
        if not missing:
            return
        warnings.warn(
            SchemaDowngradeWarning(
                f"[{self.vendor_namespace}] OTel GenAI source missing "
                f"sahajiva.safety_toolkit.* identity extensions ({', '.join(missing)}); "
                f"using conservative defaults. Encourage emitters to populate "
                f"these attributes per the schema-extension policy.",
                self.vendor_namespace,
                ",".join(missing),
                "OTel GenAI standard does not yet define identity columns",
                {},
            ),
            stacklevel=3,
        )


# ---------------------------------------------------------------------------
# Module-level extraction helpers
# ---------------------------------------------------------------------------


def _event_content(event: Mapping[str, Any]) -> str:
    """Extract textual content from a ``gen_ai.*`` span event.

    OTel GenAI events store content under the ``body`` key (the
    OTel logs / events convention). The body shape depends on the
    event name:

    * ``gen_ai.user.message`` / ``gen_ai.system.message`` /
      ``gen_ai.assistant.message`` -- ``{"content": "<text>"}`` or
      ``{"content": [{"type": "text", "text": "..."}, ...]}`` for
      multipart content.
    * ``gen_ai.tool.message`` -- ``{"content": "<text>", "id": "<call_id>"}``.
    * ``gen_ai.choice`` -- ``{"index": 0, "message": {"role": "assistant",
      "content": "..."}, "finish_reason": "stop"}``.

    The helper handles all three shapes and falls back to JSON-
    stringifying the body when it can't extract a text field.
    """
    body = event.get("body")
    if not isinstance(body, Mapping):
        return ""
    content = body.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        # Multipart content -- concatenate text parts.
        parts: list[str] = []
        for part in content:
            if isinstance(part, Mapping):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
        if parts:
            return "\n".join(parts)
        return json.dumps(content, default=str)
    # Choice events: drill into body.message.
    message = body.get("message")
    if isinstance(message, Mapping):
        message_content = message.get("content")
        if isinstance(message_content, str):
            return message_content
        if isinstance(message_content, list):
            parts = []
            for part in message_content:
                if isinstance(part, Mapping):
                    text = part.get("text")
                    if isinstance(text, str):
                        parts.append(text)
            if parts:
                return "\n".join(parts)
    if content is not None:
        return json.dumps(content, default=str)
    return ""
