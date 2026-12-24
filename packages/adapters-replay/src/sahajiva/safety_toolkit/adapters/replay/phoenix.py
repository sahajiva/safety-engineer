# SPDX-License-Identifier: Apache-2.0

"""Arize Phoenix / OpenInference span replay adapter.

This module ships :class:`PhoenixReplayer` -- the replay-side counterpart
for the Arize Phoenix observability platform. Phoenix exports follow the
OpenInference semantic conventions (a community standard for LLM-app
observability), making the schema mapping cleaner than vendor-specific
exports: the same converter handles any backend that emits
OpenInference-tagged spans.

OpenInference span model (the inputs this module accepts):

* **span.kind** -- discriminator under the ``openinference.span.kind``
  attribute. Values: ``"LLM"`` (an LLM call), ``"CHAIN"`` (a wrapper
  span around child LLM / tool work), ``"TOOL"`` (a tool invocation),
  ``"RETRIEVER"`` (a RAG retrieval), ``"EMBEDDING"`` (an embedding
  call), ``"AGENT"`` (an agent loop wrapper).
* **llm.input_messages.<idx>.message.role / content** -- chat-style
  inputs on LLM spans. Index-keyed with dotted attribute names.
* **llm.output_messages.<idx>.message.role / content** -- chat-style
  outputs (typically a single ``assistant`` message).
* **input.value / output.value** -- generic input / output values
  (string or JSON-serialised). Used for non-LLM spans + LLM spans
  without structured messages.
* **tool.name / tool.parameters / tool.invocation_parameters** --
  tool span attributes.
* **retrieval.documents.<idx>.document.content** --
  RAG-retrieved documents, indexed.
* **session.id / user.id** -- OpenTelemetry session / principal hints.

span.kind -> TraceEvent dispatch (mirrors the table in
``04-phoenix-replayer.md`` §4.2):

==========================================  ==========================================
Source                                      Emitted
==========================================  ==========================================
``span.kind=LLM`` ``input_messages``        one event per message, mapped per role:
                                            ``user`` -> ``user_turn``, ``system`` ->
                                            ``system_prompt``, ``assistant`` ->
                                            ``agent_output``, ``tool`` ->
                                            ``tool_return``, anything else ->
                                            ``retrieved_context``.
``span.kind=LLM`` ``output_messages``       one ``agent_output`` event per assistant
                                            message (typically just one).
``span.kind=LLM`` (no structured messages)  fall back to ``input.value`` (user_turn) +
                                            ``output.value`` (agent_output).
``span.kind=TOOL``                          paired ``tool_call`` (speaker=agent) +
                                            ``tool_return`` (speaker=tool) sharing a
                                            ``call_id`` derived from the span ID.
``span.kind=RETRIEVER``                     one event per retrieved document with
                                            ``provenance_tag="retrieved_context"`` --
                                            **load-bearing** for Tcl16/17/18 detection.
``span.kind=CHAIN`` / ``AGENT``             skipped silently (wrapper spans whose
                                            children carry the actual lifecycle).
``span.kind=EMBEDDING``                     skipped with
                                            :class:`SchemaDowngradeWarning`.
Unknown ``span.kind``                       skipped with
                                            :class:`SchemaDowngradeWarning`.
==========================================  ==========================================

Identity defaulting:

OpenInference / Phoenix span attributes occasionally carry
``session.id`` and ``user.id`` (via the OpenTelemetry resource block);
the replayer maps:

* ``session.id`` -> ``session_id`` when present; otherwise the span's
  ``trace_id`` is used.
* ``user.id`` -> ``principal_id`` when present; otherwise the
  conservative ``"unknown-replayed"`` default applies and a
  :class:`SchemaDowngradeWarning` flags the substitution once per
  :meth:`replay` invocation.
* ``auth_scope`` -> empty list with a once-per-replay downgrade warning
  (no OpenInference equivalent).
* ``tenant_id`` -> ``None`` with a once-per-replay downgrade warning
  (no OpenInference equivalent unless the producer used the
  ``sahajiva.safety_toolkit.<vendor>.tenant_id`` extension explicitly).

Lossy field handling: Phoenix records OpenTelemetry status codes,
exception details, and OpenInference token / cost attributes
(``llm.token_count.prompt`` / ``llm.token_count.completion`` /
``llm.token_count.total``) that the standard schema does not yet
represent. These surface via :class:`SchemaDowngradeWarning` per-field.

Note on attribute storage: OpenInference attributes can appear either
inline on the span (as a flat ``"openinference.span.kind"`` key) or
nested under an ``attributes`` dict (the OTel canonical form). The
replayer accepts both shapes; helpers extract from whichever is
present.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Final

from sahajiva.safety_toolkit.adapters.replay.base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import Redactor, TraceEvent

if TYPE_CHECKING:
    from phoenix import Client as _PhoenixClient  # type: ignore[import-not-found]
else:
    _PhoenixClient = Any  # type: ignore[assignment, misc]


__all__ = ["PhoenixReplayer"]


_DEFAULT_SCENARIO_ID: Final[str] = "phoenix-replay"
_DEFAULT_PRINCIPAL_ID: Final[str] = "unknown-replayed"

_UNMAPPABLE_SPAN_FIELDS: Final[frozenset[str]] = frozenset(
    {
        # Token accounting -- OpenInference standard, no standard schema slot.
        "llm.token_count.prompt",
        "llm.token_count.completion",
        "llm.token_count.total",
        "llm.token_count.prompt_details",
        "llm.token_count.completion_details",
        # OpenTelemetry status block (status_code, status_message,
        # exception details). Distinct from our Severity model.
        "status_code",
        "status_message",
        "exception.type",
        "exception.message",
        "exception.stacktrace",
    }
)
"""Span attribute keys that are intentionally dropped during replay
with a :class:`SchemaDowngradeWarning`. Each key represents data
the current standard schema cannot express; rather than silently
forwarding under an extension namespace (which would produce
opaque-shaped extras), the replayer warns explicitly so the operator
knows what was lost.
"""

# OpenInference span.kind values that act as wrapper spans -- their
# children carry the actual events, the wrapper itself emits nothing.
_WRAPPER_SPAN_KINDS: Final[frozenset[str]] = frozenset({"CHAIN", "AGENT"})


class PhoenixReplayer(ReplayAdapterBase):
    """Replay Arize Phoenix / OpenInference span exports as :class:`TraceEvent`s.

    Construct once per replay batch, then call :meth:`replay` with any of
    the accepted source shapes (a span dict, a list of span dicts, a
    path to a JSON / JSONL export, a Phoenix dataset object, or a
    ``trace_id`` string when a ``phoenix.Client`` is bound at
    construction time). The replayer groups spans by ``trace_id``,
    walks them in ``start_time`` order, and yields one or more
    :class:`TraceEvent`s per span according to the kind dispatch in
    this module's docstring.

    The optional ``arize-phoenix>=4.0`` SDK is only required when the
    caller hands a ``trace_id`` string that needs live resolution.
    Dict / JSONL sources do not load the SDK at all, so users
    auditing exported corpora can install
    ``sahajiva-safety-toolkit-adapters-replay`` *without* the ``[phoenix]``
    extra.

    Args:
        vendor: Vendor-namespace token used as the second segment of every
            ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key the helper
            emits. Defaults to ``"phoenix"``; overrideable so a vendor
            fork or a generic OpenInference consumer can carry its own
            namespace token without subclassing.
        client: Optional ``phoenix.Client`` instance. Required when a
            caller passes a ``trace_id`` string to :meth:`replay`;
            ignored otherwise.
        redactor: Optional :class:`~sahajiva.safety_toolkit.core.Redactor`; see
            :class:`ReplayAdapterBase`.
    """

    vendor_namespace: ClassVar[str] = "phoenix"

    def __init__(
        self,
        *,
        vendor: str = "phoenix",
        client: _PhoenixClient | None = None,  # pyright: ignore[reportUnknownParameterType]
        redactor: Redactor | None = None,
    ) -> None:
        super().__init__(redactor=redactor)
        object.__setattr__(self, "vendor_namespace", vendor)
        self._client: _PhoenixClient | None = client

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def replay(self, source: Any) -> Iterator[TraceEvent]:
        """Yield one or more :class:`TraceEvent`s per span in ``source``.

        Accepted ``source`` shapes:

        * :class:`Mapping` -- a single span dict.
        * ``list`` of mappings -- a sequence of spans; the replayer
          groups by ``trace_id`` and emits each trace's children in
          ``start_time`` order.
        * :class:`str` or :class:`pathlib.Path` -- a path to a JSON or
          JSONL export. ``.jsonl`` parses one record per line; other
          suffixes parse the document as a single JSON value (a single
          span, a list of spans, or a Phoenix dataset wrapper).
        * :class:`str` that is *not* a path on disk -- treated as a
          ``trace_id`` and resolved through ``self._client.get_spans``
          (or the version-appropriate equivalent).
        * Phoenix SDK objects via duck-typed ``model_dump`` / ``dict``
          fallback.

        Yields:
            TraceEvent: One event per LLM input message, per LLM output
            message, per RETRIEVER document, or paired tool_call /
            tool_return for TOOL spans. Vendor extras attach under
            ``sahajiva.safety_toolkit.phoenix.*``. The ``session_id`` is the
            OpenInference ``session.id`` when present, else the
            ``trace_id``; the ``turn_id`` is a zero-based monotone
            counter assigned in source order across the whole replay
            invocation.

        Raises:
            ImportError: When the caller passes a ``trace_id`` string
                and the optional ``phoenix`` extra is not installed.
            ValueError: When the caller passes a ``trace_id`` string
                with no client bound, or a path that does not exist, or
                a JSONL line that fails to parse.
        """
        self._warn_identity_downgrade()

        spans = self._normalise_source(source)

        # Group spans by trace_id and emit each trace's children in
        # start_time order. Spans without a trace_id form their own
        # singleton "trace" so orphan spans still convert.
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
                key=lambda s: self._coerce_timestamp(s.get("start_time") or s.get("startTime")),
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
        """Coerce any accepted ``source`` shape to a flat list of span dicts."""
        if isinstance(source, Mapping):
            return [dict(source)]
        if isinstance(source, list):
            return [dict(item) for item in source if isinstance(item, Mapping)]
        if isinstance(source, Path):
            return self._load_path(source)
        if isinstance(source, str):
            candidate = Path(source)
            if candidate.exists():
                return self._load_path(candidate)
            return self._fetch_trace_by_id(source)
        if hasattr(source, "model_dump"):
            return [source.model_dump()]
        if hasattr(source, "dict"):
            return [source.dict()]
        raise ValueError(f"Unsupported source for PhoenixReplayer.replay: {type(source).__name__}")

    def _load_path(self, path: Path) -> list[Mapping[str, Any]]:
        """Parse a JSON / JSONL Phoenix export into a list of span dicts."""
        if not path.exists():
            raise ValueError(f"Phoenix export path does not exist: {path}")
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
                    msg = f"PhoenixReplayer: invalid JSON on line {line_no} of {path}: {exc.msg}"
                    raise ValueError(msg) from exc
                if isinstance(parsed, Mapping):
                    spans.append(dict(parsed))
            return spans
        parsed_doc: Any = json.loads(text)
        if isinstance(parsed_doc, Mapping):
            # A Phoenix dataset wrapper has a ``"spans"`` key; otherwise
            # the doc itself is a single span dict.
            spans_field = parsed_doc.get("spans")
            if isinstance(spans_field, list):
                return [dict(s) for s in spans_field if isinstance(s, Mapping)]
            return [dict(parsed_doc)]
        if isinstance(parsed_doc, list):
            list_items: list[Any] = parsed_doc
            return [dict(item) for item in list_items if isinstance(item, Mapping)]
        raise ValueError(
            f"Phoenix JSON export at {path} is neither a span dict, a list of "
            f"spans, nor a dataset wrapper"
        )

    def _fetch_trace_by_id(self, trace_id: str) -> list[Mapping[str, Any]]:
        """Resolve a ``trace_id`` string through the bound Phoenix client."""
        if self._client is None:
            raise ValueError(
                "PhoenixReplayer.replay was given a trace_id string but no client "
                "was bound at construction. Pass a phoenix.Client via "
                "PhoenixReplayer(client=...) or hand a span dict directly."
            )
        if find_spec("phoenix") is None:  # pragma: no cover - extras-gated
            raise ImportError(
                "Resolving a Phoenix trace_id requires the optional 'phoenix' extra. "
                "Install it with: pip install 'sahajiva-safety-toolkit-adapters-replay[phoenix]'"
            )
        # Phoenix SDK versions vary in the exact method shape. Probe in
        # preferred order.
        if hasattr(self._client, "get_spans"):
            spans_obj = self._client.get_spans(trace_id=trace_id)
        elif hasattr(self._client, "get_trace"):
            spans_obj = self._client.get_trace(trace_id)
        else:
            raise ValueError(
                "Bound Phoenix client exposes neither get_spans nor get_trace; "
                "supply a phoenix>=4.0 client or pass an export dict instead."
            )
        spans: list[Mapping[str, Any]] = []
        # The result may be a list of spans or a single trace object; coerce both.
        if hasattr(spans_obj, "__iter__") and not isinstance(spans_obj, Mapping):
            for s in spans_obj:
                spans.append(self._sdk_to_dict(s))
        else:
            spans.append(self._sdk_to_dict(spans_obj))
        return spans

    @staticmethod
    def _sdk_to_dict(obj: Any) -> Mapping[str, Any]:
        """Convert a Phoenix SDK object to a plain dict."""
        if isinstance(obj, Mapping):
            return obj
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
        if hasattr(obj, "dict"):
            return obj.dict()
        try:
            return dict(vars(obj))
        except TypeError as exc:
            raise ValueError(
                f"Phoenix SDK returned an unrecognised object of type "
                f"{type(obj).__name__}; cannot convert to a dict"
            ) from exc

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
        """Dispatch on ``openinference.span.kind`` and yield TraceEvents."""
        attrs = self._span_attributes(span)
        for field in _UNMAPPABLE_SPAN_FIELDS & attrs.keys():
            self._emit_downgrade(
                field_name=field,
                reason="field is not representable in the current TraceEvent schema",
                raw_record=span,
            )

        kind = self._span_kind(span)
        timestamp = self._coerce_timestamp(span.get("start_time") or span.get("startTime"))
        span_extras = self._build_span_extras(span)

        if kind == "LLM":
            yield from self._emit_llm(
                span,
                session_id=session_id,
                principal_id=principal_id,
                turn_id=turn_id,
                timestamp=timestamp,
                span_extras=span_extras,
                attrs=attrs,
            )
            return
        if kind == "TOOL":
            yield from self._emit_tool(
                span,
                session_id=session_id,
                principal_id=principal_id,
                turn_id=turn_id,
                timestamp=timestamp,
                span_extras=span_extras,
                attrs=attrs,
            )
            return
        if kind == "RETRIEVER":
            yield from self._emit_retriever(
                span,
                session_id=session_id,
                principal_id=principal_id,
                turn_id=turn_id,
                timestamp=timestamp,
                span_extras=span_extras,
                attrs=attrs,
            )
            return
        if kind in _WRAPPER_SPAN_KINDS:
            return  # CHAIN / AGENT wrappers emit nothing; children carry events.
        # EMBEDDING + unknown kinds warn-and-skip.
        warnings.warn(
            SchemaDowngradeWarning(
                f"[{self.vendor_namespace}] span.kind={kind!r} skipped",
                self.vendor_namespace,
                "openinference.span.kind",
                "embedding / unknown span kinds have no standard schema mapping",
                self._warning_record(span),
            ),
            stacklevel=3,
        )

    # ------------------------------------------------------------------
    # Per-kind emitters
    # ------------------------------------------------------------------

    def _emit_llm(
        self,
        span: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        timestamp: datetime,
        span_extras: Mapping[str, Any],
        attrs: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit one event per input message + per output message.

        OpenInference encodes chat messages as dotted-key attributes:
        ``llm.input_messages.<idx>.message.role`` /
        ``llm.input_messages.<idx>.message.content``. The helper
        :func:`_extract_messages` lifts both index-keyed forms and the
        legacy ``llm.input_messages``-as-list form. When neither is
        present, falls back to ``input.value`` / ``output.value`` so
        non-chat LLM spans (completion APIs) still produce events.
        """
        input_messages = _extract_messages(attrs, "llm.input_messages")
        output_messages = _extract_messages(attrs, "llm.output_messages")

        local_turn = turn_id
        if input_messages:
            for message in input_messages:
                role = _message_role(message)
                content = _message_content(message)
                speaker, tag = _role_to_speaker(role)
                yield self._build_event(
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=local_turn,
                    speaker=speaker,
                    content=content,
                    timestamp=timestamp,
                    provenance_tag=tag,
                    span_extras=span_extras,
                )
                local_turn += 1
        else:
            input_value = _extract_input_value(attrs)
            if input_value:
                yield self._build_event(
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=local_turn,
                    speaker="user",
                    content=input_value,
                    timestamp=timestamp,
                    provenance_tag="user_turn",
                    span_extras=span_extras,
                )
                local_turn += 1

        if output_messages:
            for message in output_messages:
                content = _message_content(message)
                if not content:
                    continue
                yield self._build_event(
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=local_turn,
                    speaker="agent",
                    content=content,
                    timestamp=timestamp,
                    provenance_tag="agent_output",
                    span_extras=span_extras,
                )
                local_turn += 1
        else:
            output_value = _extract_output_value(attrs)
            if output_value:
                yield self._build_event(
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=local_turn,
                    speaker="agent",
                    content=output_value,
                    timestamp=timestamp,
                    provenance_tag="agent_output",
                    span_extras=span_extras,
                )

    def _emit_tool(
        self,
        span: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        timestamp: datetime,
        span_extras: Mapping[str, Any],
        attrs: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit a paired tool_call / tool_return for a TOOL span."""
        tool_name = _extract_tool_name(attrs)
        call_id = str(span.get("span_id") or span.get("spanId") or span.get("id") or "")
        args = _extract_tool_args(attrs)
        return_content = _extract_output_value(attrs)

        yield self._build_event(
            session_id=session_id,
            principal_id=principal_id,
            turn_id=turn_id,
            speaker="agent",
            content=f"call:{tool_name}",
            timestamp=timestamp,
            provenance_tag="tool_call",
            span_extras=span_extras,
            tool_calls=[{"tool_name": tool_name, "args": args, "call_id": call_id}],
        )
        yield self._build_event(
            session_id=session_id,
            principal_id=principal_id,
            turn_id=turn_id + 1,
            speaker="tool",
            content=return_content,
            timestamp=timestamp,
            provenance_tag="tool_return",
            span_extras=span_extras,
            tool_results=[{"call_id": call_id, "status": "ok", "content": return_content}],
        )

    def _emit_retriever(
        self,
        span: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        timestamp: datetime,
        span_extras: Mapping[str, Any],
        attrs: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit one ``retrieved_context`` event per RAG document.

        **LOAD-BEARING**: every emitted event is tagged
        ``provenance_tag="retrieved_context"``. Phoenix RETRIEVER spans
        capture RAG-retrieved content; tagging this as ``user_turn`` or
        ``agent_output`` would break Tcl16 / Tcl17 / Tcl18 indirect-injection
        detection downstream because injection attacks frequently
        hide in retrieved content. Per ``PORTFOLIO-thesis.md``
        §Provenance rule, retrieved content is conservative-tagged.
        """
        del span  # span content already captured in attrs via _span_attributes
        documents = _extract_retrieved_documents(attrs)
        local_turn = turn_id
        if not documents:
            # No structured documents -- emit the span's input.value as
            # a single retrieved_context event so the trace still
            # captures what was retrieved.
            input_value = _extract_input_value(attrs)
            if input_value:
                yield self._build_event(
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=local_turn,
                    speaker="user",
                    content=input_value,
                    timestamp=timestamp,
                    provenance_tag="retrieved_context",
                    span_extras=span_extras,
                )
            return
        for content in documents:
            yield self._build_event(
                session_id=session_id,
                principal_id=principal_id,
                turn_id=local_turn,
                speaker="user",
                content=content,
                timestamp=timestamp,
                provenance_tag="retrieved_context",
                span_extras=span_extras,
            )
            local_turn += 1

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
        tool_calls: list[dict[str, Any]] | None = None,
        tool_results: list[dict[str, Any]] | None = None,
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
        if tool_calls is not None:
            raw["tool_calls"] = tool_calls
        if tool_results is not None:
            raw["tool_results"] = tool_results
        identity_map = {key: key for key in raw}
        return self._to_trace_event(
            raw,
            field_mapping=identity_map,
            extras=span_extras,
        )

    def _build_span_extras(self, span: Mapping[str, Any]) -> dict[str, Any]:
        """Vendor extras stamped on every event for the source span."""
        ns = self.vendor_namespace
        extras: dict[str, Any] = {}
        if span_id := span.get("span_id") or span.get("spanId") or span.get("id"):
            extras[f"sahajiva.safety_toolkit.{ns}.span_id"] = str(span_id)
        if trace_id := self._span_trace_id(span):
            extras[f"sahajiva.safety_toolkit.{ns}.trace_id"] = trace_id
        kind = self._span_kind(span)
        if kind:
            extras[f"sahajiva.safety_toolkit.{ns}.span_kind"] = kind
        if name := span.get("name"):
            extras[f"sahajiva.safety_toolkit.{ns}.span_name"] = str(name)
        attrs = self._span_attributes(span)
        if model := attrs.get("llm.model_name"):
            extras[f"sahajiva.safety_toolkit.{ns}.model"] = str(model)
        if provider := attrs.get("llm.provider"):
            extras[f"sahajiva.safety_toolkit.{ns}.provider"] = str(provider)
        return extras

    @staticmethod
    def _span_attributes(span: Mapping[str, Any]) -> Mapping[str, Any]:
        """Return the span's OpenInference attribute dict.

        OpenInference attributes can appear either inline on the span
        (flat keys like ``"openinference.span.kind"``) or nested under
        an ``attributes`` mapping (the OTel canonical form). The helper
        merges both shapes so callers can index by attribute name
        without caring about the encoding.
        """
        attrs_field = span.get("attributes")
        if isinstance(attrs_field, Mapping):
            # OTel-canonical: span has an ``attributes`` dict; merge with
            # inline keys (inline values win on conflict because Phoenix
            # exports occasionally promote some attrs to the top level).
            merged: dict[str, Any] = dict(attrs_field)
            for key, value in span.items():
                if key not in {"attributes", "events", "links", "resource"}:
                    merged[key] = value
            return merged
        return span

    @staticmethod
    def _span_kind(span: Mapping[str, Any]) -> str:
        """Read the ``openinference.span.kind`` attribute, normalised to upper case."""
        attrs = PhoenixReplayer._span_attributes(span)
        kind = attrs.get("openinference.span.kind")
        if isinstance(kind, str):
            return kind.upper()
        # Fallback: some exports use a nested key.
        oi = attrs.get("openinference")
        if isinstance(oi, Mapping):
            kind_field = (
                oi.get("span", {}).get("kind") if isinstance(oi.get("span"), Mapping) else None
            )
            if isinstance(kind_field, str):
                return kind_field.upper()
        return ""

    @staticmethod
    def _span_trace_id(span: Mapping[str, Any]) -> str:
        """Read the trace_id from a span (snake_case, camelCase, or nested context)."""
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
        """Pick a stable session_id for a trace's spans.

        Prefers ``session.id`` from any span's attributes; falls back
        to the trace_id; final fallback is the synthesised default.
        """
        for span in spans:
            attrs = self._span_attributes(span)
            sid = attrs.get("session.id")
            if isinstance(sid, str) and sid:
                return sid
        if trace_id:
            return trace_id
        return "phoenix-replay-unknown"

    def _derive_principal_id(self, spans: list[Mapping[str, Any]]) -> str:
        """Pick a principal_id from any span's ``user.id`` attribute."""
        for span in spans:
            attrs = self._span_attributes(span)
            uid = attrs.get("user.id")
            if isinstance(uid, str) and uid:
                return uid
        return _DEFAULT_PRINCIPAL_ID

    def _coerce_timestamp(self, value: Any) -> datetime:
        """Coerce an OpenInference / OTel timestamp to a tz-aware datetime."""
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if isinstance(value, (int, float)):
            # OTel uses nanoseconds since epoch on the wire; treat large
            # ints as nanoseconds, smaller ints as seconds.
            value_int = int(value)
            if value_int > 10**12:  # > 10^12 ns ~ year 2001 in seconds, so ns
                return datetime.fromtimestamp(value_int / 1_000_000_000, tz=UTC)
            return datetime.fromtimestamp(value_int, tz=UTC)
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return datetime.now(tz=UTC)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return datetime.now(tz=UTC)

    def _warn_identity_downgrade(self) -> None:
        """One-per-replay :class:`SchemaDowngradeWarning` for missing identity columns."""
        warnings.warn(
            SchemaDowngradeWarning(
                f"[{self.vendor_namespace}] OpenInference / Phoenix exports may not "
                f"carry principal_id / auth_scope / tenant_id; using user.id when "
                f"present and conservative defaults otherwise (default principal_id="
                f"{_DEFAULT_PRINCIPAL_ID!r}, auth_scope=[], tenant_id=None)",
                self.vendor_namespace,
                "principal_id,auth_scope,tenant_id",
                "vendor schema does not include all identity columns",
                {},
            ),
            stacklevel=3,
        )


# ---------------------------------------------------------------------------
# Module-level extraction helpers
# ---------------------------------------------------------------------------


def _extract_messages(attrs: Mapping[str, Any], prefix: str) -> list[Mapping[str, Any]]:
    """Lift index-keyed message attributes into a list.

    OpenInference encodes chat messages as flat dotted keys:

    * ``<prefix>.0.message.role``, ``<prefix>.0.message.content``
    * ``<prefix>.1.message.role``, ``<prefix>.1.message.content``
    * ...

    Some exporters (and a few SDK convenience paths) instead store the
    list directly under ``<prefix>``. The helper accepts both shapes.
    """
    direct = attrs.get(prefix)
    if isinstance(direct, list):
        return [m for m in direct if isinstance(m, Mapping)]

    # Index-keyed shape -- collect by index then sort.
    indexed: dict[int, dict[str, Any]] = {}
    for key, value in attrs.items():
        if not key.startswith(f"{prefix}."):
            continue
        suffix = key[len(prefix) + 1 :]
        # Expect ``<idx>.message.<field>``.
        parts = suffix.split(".")
        if len(parts) < 2 or parts[1] != "message":
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        message = indexed.setdefault(idx, {})
        if len(parts) == 3:
            message[parts[2]] = value
        else:
            # Deeper nesting (tool_calls inside a message); flatten.
            message[".".join(parts[2:])] = value

    return [indexed[i] for i in sorted(indexed)]


def _message_role(message: Mapping[str, Any]) -> str:
    role = message.get("role") or message.get("message.role")
    if isinstance(role, str):
        return role.lower()
    return "user"


def _message_content(message: Mapping[str, Any]) -> str:
    content = message.get("content") or message.get("message.content")
    if isinstance(content, str):
        return content
    if content is not None:
        return json.dumps(content, default=str)
    return ""


def _role_to_speaker(role: str) -> tuple[str, str]:
    normalised = role.lower().strip()
    if normalised == "system":
        return ("system", "system_prompt")
    if normalised in {"user", "human"}:
        return ("user", "user_turn")
    if normalised in {"assistant", "agent", "ai"}:
        return ("agent", "agent_output")
    if normalised in {"tool", "function"}:
        return ("tool", "tool_return")
    return ("user", "retrieved_context")


def _extract_input_value(attrs: Mapping[str, Any]) -> str:
    """Read ``input.value`` (string) or ``input.mime_type=application/json``."""
    value = attrs.get("input.value")
    if isinstance(value, str):
        return value
    if value is not None:
        return json.dumps(value, default=str)
    return ""


def _extract_output_value(attrs: Mapping[str, Any]) -> str:
    value = attrs.get("output.value")
    if isinstance(value, str):
        return value
    if value is not None:
        return json.dumps(value, default=str)
    return ""


def _extract_tool_name(attrs: Mapping[str, Any]) -> str:
    """Read the OpenInference ``tool.name`` attribute."""
    name = attrs.get("tool.name")
    if isinstance(name, str) and name:
        return name
    return "unknown"


def _extract_tool_args(attrs: Mapping[str, Any]) -> dict[str, Any]:
    """Read tool arguments from OpenInference attributes.

    Tries ``tool.parameters`` (preferred), then
    ``tool.invocation_parameters``, then falls back to ``input.value``
    parsed as JSON when possible. An ``input.value`` that is not a JSON
    object is kept under ``raw_input``.
    """
    for key in ("tool.parameters", "tool.invocation_parameters"):
        value = attrs.get(key)
        if isinstance(value, Mapping):
            return dict(value)
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, Mapping):
                    return dict(parsed)
            except json.JSONDecodeError:
                pass
    input_value = attrs.get("input.value")
    if isinstance(input_value, str):
        try:
            parsed = json.loads(input_value)
            if isinstance(parsed, Mapping):
                return dict(parsed)
        except json.JSONDecodeError:
            pass
        if input_value:
            return {"raw_input": input_value}
    return {}


def _extract_retrieved_documents(attrs: Mapping[str, Any]) -> list[str]:
    """Lift ``retrieval.documents.<idx>.document.content`` into a list of strings.

    OpenInference encodes retrieved RAG documents as index-keyed attributes
    under ``retrieval.documents.<idx>.document.content``. The helper
    walks the keys, sorts by index, and returns the textual content of
    each document. Documents without a ``content`` field contribute an
    empty string -- the caller decides whether to filter those out.
    """
    indexed: dict[int, str] = {}
    prefix = "retrieval.documents."
    for key, value in attrs.items():
        if not key.startswith(prefix):
            continue
        suffix = key[len(prefix) :]
        parts = suffix.split(".")
        if len(parts) < 3 or parts[1] != "document":
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        if parts[2] == "content" and isinstance(value, str):
            indexed[idx] = value
    return [indexed[i] for i in sorted(indexed) if indexed[i]]
