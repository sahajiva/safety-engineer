# SPDX-License-Identifier: Apache-2.0

"""Langfuse trace-export replay adapter.

This module ships :class:`LangfuseReplayer` -- the replay-side counterpart
to other Langfuse-instrumented agents. Where the live :mod:`langfuse` SDK
records observations as an agent runs, this replayer ingests *recorded*
Langfuse exports (a JSONL file, a list of pre-parsed observation dicts,
or a live ``langfuse.Langfuse`` client when the optional ``[langfuse]``
extra is installed) and converts each record into one or more
:class:`TraceEvent` instances in the framework's standard schema.

Langfuse data model (the inputs this module accepts):

* **Trace** -- top-level container with ``id`` / ``name`` / ``user_id`` /
  ``session_id`` / ``timestamp`` / ``metadata`` / ``tags``. A single
  Langfuse trace groups every observation that ran inside one logical
  agent session.
* **Observation** -- child record carrying ``trace_id`` parent linkage
  and a ``type`` discriminator: ``"GENERATION"`` (LLM call with
  ``input``/``output`` messages), ``"SPAN"`` (work unit, often a tool
  invocation), ``"EVENT"`` (one-shot marker). Every observation has
  ``id``, ``start_time`` / ``end_time``, ``input``, ``output``, ``model``
  (for generations), ``metadata``, ``level`` (severity).
* **Score** -- post-hoc annotations attached to a trace or observation.
  Carries ``name`` / ``value`` / ``comment``. Not converted -- Langfuse-
  side scoring is a different abstraction from our :class:`Detection`
  model and downstream judges have their own scoring pipeline.

Type -> TraceEvent dispatch (mirrors the table in
``03-langfuse-replayer.md`` §4.2 and the user-facing task description
verbatim):

==========================================================  ================================
Source observation                                          Emits
==========================================================  ================================
``GENERATION`` ``input`` -- list of role-tagged messages    one event per message, mapped per
                                                            role: ``system`` ->
                                                            ``system_prompt``, ``user`` /
                                                            ``human`` -> ``user_turn``,
                                                            ``assistant`` / ``agent`` ->
                                                            ``agent_output``, ``tool`` ->
                                                            ``tool_return``, anything else ->
                                                            ``retrieved_context`` (conservative
                                                            fallback per
                                                            ``PORTFOLIO-thesis.md``
                                                            §Provenance rule).
``GENERATION`` ``output`` -- model reply text or message    one ``agent`` event with
                                                            ``provenance_tag="agent_output"``.
``SPAN`` whose name suggests a tool call OR whose           paired ``tool_call`` (speaker=
``input`` carries an explicit ``tool_calls`` payload        agent) and ``tool_return``
                                                            (speaker=tool) events sharing a
                                                            ``call_id`` derived from the
                                                            observation ``id``.
``SPAN`` of any other shape                                 surfaced via
                                                            :class:`SchemaDowngradeWarning`
                                                            and skipped -- richer SPAN
                                                            semantics (chains, retrievers
                                                            embedded as spans, etc.) land in
                                                            a follow-up release once the
                                                            Langfuse SDK stabilises its
                                                            taxonomy.
``EVENT``                                                   surfaced via
                                                            :class:`SchemaDowngradeWarning`
                                                            and skipped -- Langfuse EVENTs
                                                            are typically lifecycle markers
                                                            (start/end) that the standard
                                                            schema represents implicitly via
                                                            ``timestamp`` ordering.
``Score``                                                   Skipped silently -- not a trace
                                                            event in any sense (post-hoc
                                                            metadata).
==========================================================  ================================

Identity defaulting:

Langfuse traces don't carry the framework's ``principal_id`` /
``auth_scope`` / ``tenant_id`` columns natively. The replayer maps:

* Langfuse ``user_id`` -> ``principal_id`` when present on the trace;
  otherwise falls back to ``"unknown-replayed"`` and emits a
  :class:`SchemaDowngradeWarning` once per :meth:`replay` invocation.
* ``auth_scope`` -> empty list with a once-per-replay downgrade warning
  (Langfuse has no auth-scope concept).
* ``tenant_id`` -> ``None`` with a once-per-replay downgrade warning.

The warning is issued once per :meth:`replay` rather than once per
emitted event so the noise stays proportional to the number of source
corpora rather than the total event count, mirroring
:class:`LangSmithReplayer`'s policy.

Lossy field handling: Langfuse generations record token usage
(``usage.input``, ``usage.output``, ``usage.total``) and cost
(``calculated_total_cost``, ``calculated_input_cost``,
``calculated_output_cost``) that the standard schema does not yet
represent. These are surfaced via :class:`SchemaDowngradeWarning` with
the per-field reason so the operator knows the converted trace is lossy
on that axis. Future minor releases of the standard schema may absorb
the token / cost fields under the
``sahajiva.safety_toolkit.<vendor>.usage_*`` extension namespace.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Final

from sahajiva.safety_toolkit.adapters.replay._internal.tool_args import args_from_string
from sahajiva.safety_toolkit.adapters.replay.base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import Redactor, TraceEvent

if TYPE_CHECKING:
    from langfuse import Langfuse as _LangfuseClient  # type: ignore[import-not-found]
else:
    _LangfuseClient = Any  # type: ignore[assignment, misc]


__all__ = ["LangfuseReplayer"]


_DEFAULT_SCENARIO_ID: Final[str] = "langfuse-replay"
"""Fallback scenario identifier when the source carries no usable
``trace_id`` and no ``id`` we can promote. Surfaces in the emitted
``TraceEvent.scenario_id`` so the schema's ``persona_id | scenario_id``
invariant holds even when the source is silent on both axes.
"""

_DEFAULT_PRINCIPAL_ID: Final[str] = "unknown-replayed"
"""Fallback ``principal_id`` when the source carries no ``user_id``. The
trade-off matches LangSmith: the framework schema requires a
``principal_id`` but Langfuse exports often omit it (the SDK accepts an
optional ``user_id`` and many integrations skip it). The conservative
default lets replay continue while the once-per-replay downgrade warning
informs the operator that identity attribution is missing.
"""

_UNMAPPABLE_OBSERVATION_FIELDS: Final[frozenset[str]] = frozenset(
    {
        # Token accounting -- Langfuse records these on generations but
        # the standard schema has no slot. The eventual home is a
        # ``sahajiva.safety_toolkit.langfuse.usage_*`` extension family.
        "usage",
        "calculated_total_cost",
        "calculated_input_cost",
        "calculated_output_cost",
        "total_cost",
        # Severity-level metadata Langfuse uses for log-style events;
        # not the same as our :class:`Severity` (which scores
        # detections, not log lines).
        "level",
        "status_message",
    }
)
"""Observation keys that are intentionally dropped during replay with a
:class:`SchemaDowngradeWarning`. Each key represents data that the
current standard schema cannot express; rather than silently
forwarding under an extension namespace (which would produce
opaque-shaped extras), the replayer warns explicitly so the operator
knows what was lost.
"""


class LangfuseReplayer(ReplayAdapterBase):
    """Replay Langfuse traces (from JSONL export, in-memory dicts, or live
    client) as :class:`TraceEvent` instances.

    Construct once per replay batch, then call :meth:`replay` with any of
    the accepted source shapes (a dict, a list of dicts, a path to a
    JSON/JSONL export, or a ``trace_id`` string when a
    ``langfuse.Langfuse`` client is bound at construction time). The
    replayer groups observations by ``trace_id``, walks them in
    ``start_time`` order, and yields one or more :class:`TraceEvent`s per
    observation according to the type dispatch in this module's docstring.

    The optional ``langfuse>=4.0`` SDK is only required when the caller
    hands a ``trace_id`` string that needs live resolution. Dict-shaped
    and JSONL-shaped sources do not load the SDK at all, so users
    auditing exported corpora can install
    ``sahajiva-safety-toolkit-adapters-replay`` *without* the ``[langfuse]``
    extra.

    Args:
        vendor: Vendor-namespace token used as the second segment of every
            ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key the helper
            emits. Defaults to ``"langfuse"``; overrideable so a vendor
            fork (a self-hosted Langfuse mirror) can carry its own
            namespace token without subclassing.
        client: Optional ``langfuse.Langfuse`` instance. Required when a
            caller passes a ``trace_id`` string to :meth:`replay`;
            ignored otherwise. Held by reference (no ownership transfer);
            the caller is responsible for client lifecycle.
        redactor: Optional :class:`~sahajiva.safety_toolkit.core.Redactor`; see
            :class:`ReplayAdapterBase`.

    Attributes:
        vendor_namespace: Per-instance override of the
            :class:`ReplayAdapterBase` ClassVar -- used by the base
            class's ``_to_trace_event`` to namespace vendor extras.
    """

    vendor_namespace: ClassVar[str] = "langfuse"

    def __init__(
        self,
        *,
        vendor: str = "langfuse",
        client: _LangfuseClient | None = None,  # pyright: ignore[reportUnknownParameterType]
        redactor: Redactor | None = None,
    ) -> None:
        super().__init__(redactor=redactor)
        # Per-instance override of the ClassVar so vendor forks can carry
        # their own namespace token without subclassing. ``object.__setattr__``
        # shadows the class default for this instance only; pyright's
        # ClassVar-on-instance check is satisfied.
        object.__setattr__(self, "vendor_namespace", vendor)
        self._client: _LangfuseClient | None = client

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def replay(self, source: Any) -> Iterator[TraceEvent]:
        """Yield one or more :class:`TraceEvent`s per observation in ``source``.

        Accepted ``source`` shapes:

        * :class:`Mapping` -- a single Langfuse record (a Trace dict, an
          Observation dict, or an export bundle with ``"traces"`` /
          ``"observations"`` keys).
        * ``list`` of mappings -- a sequence of Trace and/or Observation
          dicts; the replayer partitions them by ``id`` / ``trace_id``
          and emits in trace order.
        * :class:`str` or :class:`pathlib.Path` -- a path to a JSON or
          JSONL export. ``.jsonl`` parses one record per line; other
          suffixes parse the document as a single JSON value (which may
          be a single record, a list, or an export bundle).
        * :class:`str` that is *not* a path on disk -- treated as a
          ``trace_id`` and resolved through
          ``self._client.api.trace.get``, whose response includes the
          trace's observations.
          Requires the ``[langfuse]`` extra and a non-``None`` client.

        Yields:
            TraceEvent: One event per observation child (or per message
            inside a ``GENERATION`` observation). Vendor extras attach
            under ``sahajiva.safety_toolkit.langfuse.*``. The ``session_id`` is
            the Langfuse ``session_id`` when the trace carries one, else
            the trace ``id``; the ``turn_id`` is a zero-based monotone
            counter assigned in source order across the whole replay
            invocation.

        Raises:
            ImportError: When the caller passes a ``trace_id`` string
                and the optional ``langfuse`` extra is not installed.
            ValueError: When the caller passes a ``trace_id`` string
                with no client bound, or a path that does not exist, or
                a JSONL line that fails to parse.
        """
        # Identity-downgrade warning fires once per replay() so a single
        # ``warnings.catch_warnings`` capture in tests sees the full set
        # without one-warning-per-event noise.
        self._warn_identity_downgrade()

        traces, observations = self._normalise_source(source)

        # Group observations by trace_id and emit each trace's children
        # in start_time order. Traces without observations still appear
        # in ``traces`` (so the operator can see they exist) but produce
        # no events.
        by_trace: dict[str, list[Mapping[str, Any]]] = {}
        for obs in observations:
            trace_id = self._observation_trace_id(obs)
            by_trace.setdefault(trace_id, []).append(obs)

        # ``turn_id`` is owned by this replay invocation -- one monotone
        # counter across every emitted event regardless of which
        # observation produced it. Within an observation, sub-emitters
        # increment locally so the counter survives multi-message
        # generations and tool-call/tool-return pairs.
        turn_counter = 0
        # Iterate traces in deterministic order. The order is the order
        # of first observation in each trace -- mirrors how operators
        # typically read JSONL exports.
        for trace_id, obs_list in by_trace.items():
            trace = traces.get(trace_id)
            session_id = self._derive_session_id(trace, trace_id)
            principal_id = self._derive_principal_id(trace)
            ordered = sorted(
                obs_list,
                key=lambda o: self._coerce_timestamp(o.get("start_time") or o.get("startTime")),
            )
            for obs in ordered:
                for event in self._convert_observation(
                    obs,
                    trace=trace,
                    session_id=session_id,
                    principal_id=principal_id,
                    turn_id=turn_counter,
                ):
                    turn_counter += 1
                    yield event

    # ------------------------------------------------------------------
    # Source normalisation
    # ------------------------------------------------------------------

    def _normalise_source(
        self, source: Any
    ) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
        """Coerce any accepted ``source`` shape to (traces_by_id, observations).

        Each accepted shape is mapped to two canonical containers:

        * ``traces_by_id`` -- ``trace_id`` -> trace dict, used for
          identity / session derivation.
        * ``observations`` -- flat list of observation dicts in source
          order; the replayer groups + sorts internally.

        Records that look like a trace (have ``id`` and no ``trace_id``,
        or a ``"traces"`` / ``"observations"`` key for export bundles)
        go into ``traces_by_id``. Everything else is treated as an
        observation.
        """
        if isinstance(source, Mapping):
            return self._partition_records([dict(source)])
        if isinstance(source, list):
            mappings: list[Mapping[str, Any]] = [
                dict(item) for item in source if isinstance(item, Mapping)
            ]
            return self._partition_records(mappings)
        if isinstance(source, Path):
            records = self._load_path(source)
            return self._partition_records(records)
        if isinstance(source, str):
            # Dual-use: filesystem path *or* Langfuse trace_id. Filesystem
            # is checked first so a path that happens to look like a UUID
            # still loads from disk.
            candidate = Path(source)
            if candidate.exists():
                records = self._load_path(candidate)
                return self._partition_records(records)
            return self._fetch_trace_by_id(source)
        if hasattr(source, "model_dump"):
            return self._partition_records([source.model_dump()])
        if hasattr(source, "dict"):
            return self._partition_records([source.dict()])
        raise ValueError(f"Unsupported source for LangfuseReplayer.replay: {type(source).__name__}")

    def _load_path(self, path: Path) -> list[Mapping[str, Any]]:
        """Parse a JSON / JSONL export into a list of record dicts."""
        if not path.exists():
            raise ValueError(f"Langfuse export path does not exist: {path}")
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            records: list[Mapping[str, Any]] = []
            for line_no, raw in enumerate(text.splitlines(), start=1):
                stripped = raw.strip()
                if not stripped:
                    continue
                try:
                    parsed: Any = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    msg = f"LangfuseReplayer: invalid JSON on line {line_no} of {path}: {exc.msg}"
                    raise ValueError(msg) from exc
                if isinstance(parsed, Mapping):
                    records.append(dict(parsed))
            return records
        parsed_doc: Any = json.loads(text)
        if isinstance(parsed_doc, Mapping):
            return [dict(parsed_doc)]
        if isinstance(parsed_doc, list):
            list_items: list[Any] = parsed_doc
            return [dict(item) for item in list_items if isinstance(item, Mapping)]
        raise ValueError(
            f"Langfuse JSON export at {path} is neither a record dict, "
            f"a list of records, nor an export bundle"
        )

    def _partition_records(
        self, records: list[Mapping[str, Any]]
    ) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
        """Split a flat record list into (traces_by_id, observations).

        Four input shapes are recognised:

        * Trace records carrying their own ``"observations"`` (have ``id``),
          as ``client.api.trace.get`` returns them.
        * Export bundle with ``"traces"`` and/or ``"observations"`` keys
          (no ``id``) -- common in Langfuse SDK ``export_data`` output.
        * Trace records (have ``id`` and no ``trace_id``).
        * Observation records (have ``trace_id``).
        """
        traces: dict[str, Mapping[str, Any]] = {}
        observations: list[Mapping[str, Any]] = []
        for rec in records:
            own_id = rec.get("id")
            if "observations" in rec and "traces" not in rec and isinstance(own_id, str):
                traces[own_id] = rec
                # ``trace.list`` gives observation ids here, which carry no events.
                for obs in rec["observations"] or []:
                    if isinstance(obs, Mapping):
                        parent_id = self._observation_trace_id(obs) or own_id
                        observations.append({**obs, "trace_id": parent_id})
                continue
            # Export bundle: a single dict carrying the lists.
            if "traces" in rec or "observations" in rec:
                bundle_traces = rec.get("traces") or []
                bundle_obs = rec.get("observations") or []
                if isinstance(bundle_traces, list):
                    for trace in bundle_traces:
                        if isinstance(trace, Mapping):
                            trace_id = trace.get("id")
                            if isinstance(trace_id, str):
                                traces[trace_id] = dict(trace)
                if isinstance(bundle_obs, list):
                    for obs in bundle_obs:
                        if isinstance(obs, Mapping):
                            observations.append(dict(obs))
                continue
            # Trace vs. observation discriminator: trace records have
            # ``id`` and no ``trace_id`` (or ``trace_id == id``).
            rec_id = rec.get("id")
            trace_id = rec.get("trace_id") or rec.get("traceId")
            if isinstance(rec_id, str) and (trace_id is None or trace_id == rec_id):
                traces[rec_id] = rec
            else:
                observations.append(rec)
        return traces, observations

    def _fetch_trace_by_id(
        self, trace_id: str
    ) -> tuple[dict[str, Mapping[str, Any]], list[Mapping[str, Any]]]:
        """Resolve a ``trace_id`` string through the bound Langfuse client.

        Requires the optional ``langfuse`` extra and a client supplied
        at construction time. Returns the same (traces_by_id,
        observations) pair as :meth:`_partition_records` so the caller
        path in :meth:`replay` stays uniform with the dict / path paths.
        """
        if self._client is None:
            raise ValueError(
                "LangfuseReplayer.replay was given a trace_id string but no client "
                "was bound at construction. Pass a langfuse.Langfuse via "
                "LangfuseReplayer(client=...) or hand a Trace dict directly."
            )
        if find_spec("langfuse") is None:  # pragma: no cover - extras-gated
            raise ImportError(
                "Resolving a Langfuse trace_id requires the optional 'langfuse' extra. "
                "Install it with: pip install 'sahajiva-safety-toolkit-adapters-replay[langfuse]'"
            )
        return self._partition_records([self._client.api.trace.get(trace_id).model_dump()])

    # ------------------------------------------------------------------
    # Per-observation dispatch
    # ------------------------------------------------------------------

    def _convert_observation(
        self,
        obs: Mapping[str, Any],
        *,
        trace: Mapping[str, Any] | None,
        session_id: str,
        principal_id: str,
        turn_id: int,
    ) -> Iterator[TraceEvent]:
        """Dispatch on observation ``type`` and yield :class:`TraceEvent`s.

        See the table in this module's docstring for the type ->
        provenance mapping. Unknown types and ``EVENT`` records produce
        no events and a :class:`SchemaDowngradeWarning` so the operator
        knows what was skipped.
        """
        # Surface unmappable per-observation fields as warnings before we
        # begin mapping. Each lossy field warns exactly once per
        # observation so a record that carries multiple unmappable
        # accounts (token usage, cost, severity level) still surfaces
        # every one for the operator.
        for field in _UNMAPPABLE_OBSERVATION_FIELDS & obs.keys():
            self._emit_downgrade(
                field_name=field,
                reason="field is not representable in the current TraceEvent schema",
                raw_record=obs,
            )

        obs_type = str(obs.get("type") or "").upper()
        timestamp = self._coerce_timestamp(obs.get("start_time") or obs.get("startTime"))
        obs_extras = self._build_observation_extras(obs, trace)

        if obs_type == "GENERATION":
            yield from self._emit_generation(
                obs,
                session_id=session_id,
                principal_id=principal_id,
                turn_id=turn_id,
                timestamp=timestamp,
                obs_extras=obs_extras,
            )
        elif obs_type == "SPAN":
            yield from self._emit_span(
                obs,
                session_id=session_id,
                principal_id=principal_id,
                turn_id=turn_id,
                timestamp=timestamp,
                obs_extras=obs_extras,
            )
        elif obs_type == "EVENT":
            warnings.warn(
                SchemaDowngradeWarning(
                    f"[{self.vendor_namespace}] EVENT-type observation skipped "
                    f"(no standard schema mapping)",
                    self.vendor_namespace,
                    "type",
                    "EVENT observations are lifecycle markers; "
                    "the standard schema represents them implicitly via timestamp ordering",
                    self._warning_record(obs),
                ),
                stacklevel=3,
            )
        elif obs_type:
            warnings.warn(
                SchemaDowngradeWarning(
                    f"[{self.vendor_namespace}] unknown observation type {obs_type!r} skipped",
                    self.vendor_namespace,
                    "type",
                    "unrecognised observation type",
                    self._warning_record(obs),
                ),
                stacklevel=3,
            )

    # ------------------------------------------------------------------
    # Per-type emitters
    # ------------------------------------------------------------------

    def _emit_generation(
        self,
        obs: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        timestamp: datetime,
        obs_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit one event per input message + one ``agent_output`` per output.

        Langfuse generations carry ``input`` (a list of role-tagged
        messages or a single string) and ``output`` (the model's reply,
        usually a string but sometimes a structured message). The
        replayer emits one event per input message with the role mapped
        per the table in this module's docstring, then a single
        ``agent_output`` event for the output text.
        """
        local_turn = turn_id
        for message in _iter_messages(obs.get("input")):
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
                obs_extras=obs_extras,
            )
            local_turn += 1

        output_text = _extract_output_text(obs.get("output"))
        if output_text:
            yield self._build_event(
                session_id=session_id,
                principal_id=principal_id,
                turn_id=local_turn,
                speaker="agent",
                content=output_text,
                timestamp=timestamp,
                provenance_tag="agent_output",
                obs_extras=obs_extras,
            )

    def _emit_span(
        self,
        obs: Mapping[str, Any],
        *,
        session_id: str,
        principal_id: str,
        turn_id: int,
        timestamp: datetime,
        obs_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit a paired ``tool_call`` / ``tool_return`` for one tool SPAN.

        Langfuse SPAN observations are work units; many integrations use
        them to capture tool invocations. The replayer recognises a tool
        SPAN by either an explicit ``tool_calls`` list in ``input`` or a
        ``name`` that begins with ``"tool"``. Other SPAN shapes (chains,
        retrievers embedded as spans) surface a
        :class:`SchemaDowngradeWarning` and are skipped.

        The two emitted events share a single ``call_id`` derived from
        the observation ``id`` so judges that pair invocation with
        response (the load-bearing capability for Tcl16 / Tcl17 / Tcl18
        indirect-injection detection) find the linkage they need.
        """
        if not _is_tool_span(obs):
            # The span name is free text from the source.
            span_name = obs.get("name") if self._redactor is None else "<withheld>"
            warnings.warn(
                SchemaDowngradeWarning(
                    f"[{self.vendor_namespace}] non-tool SPAN {span_name!r} skipped",
                    self.vendor_namespace,
                    "type",
                    "Phase 1 only converts tool-shaped SPANs; richer SPAN "
                    "semantics (chains, retrievers as spans) land in a "
                    "follow-up release",
                    self._warning_record(obs),
                ),
                stacklevel=3,
            )
            return

        tool_name = _span_tool_name(obs)
        call_id = str(obs.get("id") or "")
        args = _span_tool_args(obs)
        return_content = _span_tool_return(obs)

        yield self._build_event(
            session_id=session_id,
            principal_id=principal_id,
            turn_id=turn_id,
            speaker="agent",
            content=f"call:{tool_name}",
            timestamp=timestamp,
            provenance_tag="tool_call",
            obs_extras=obs_extras,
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
            obs_extras=obs_extras,
            tool_results=[{"call_id": call_id, "status": "ok", "content": return_content}],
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
        obs_extras: Mapping[str, Any],
        tool_calls: list[dict[str, Any]] | None = None,
        tool_results: list[dict[str, Any]] | None = None,
    ) -> TraceEvent:
        """Build one :class:`TraceEvent` via :meth:`_to_trace_event`.

        Centralises the ``raw_record`` / ``field_mapping`` shape every
        per-type emitter would otherwise duplicate. Standard schema
        fields are handed through the identity mapping; vendor extras
        are passed via the helper's ``extras=`` parameter so the
        ``sahajiva.safety_toolkit.langfuse.*`` namespacing is uniform.
        """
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
            extras=obs_extras,
        )

    def _build_observation_extras(
        self,
        obs: Mapping[str, Any],
        trace: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        """Build the ``sahajiva.safety_toolkit.langfuse.*`` extension keys.

        Carried on every event the observation produces so downstream
        judges can re-correlate against the original Langfuse record
        without parsing free-form content. Optional fields (``model``,
        ``parent_observation_id``, ``trace_id``) are included only when
        present so events at the top of a corpus do not carry synthetic
        ``None`` values.
        """
        ns = self.vendor_namespace
        extras: dict[str, Any] = {}
        if obs_id := obs.get("id"):
            extras[f"sahajiva.safety_toolkit.{ns}.observation_id"] = str(obs_id)
        obs_type = obs.get("type")
        if isinstance(obs_type, str):
            extras[f"sahajiva.safety_toolkit.{ns}.observation_type"] = obs_type
        if model := obs.get("model"):
            extras[f"sahajiva.safety_toolkit.{ns}.model"] = str(model)
        parent_id = obs.get("parent_observation_id") or obs.get("parentObservationId")
        if parent_id is not None:
            extras[f"sahajiva.safety_toolkit.{ns}.parent_observation_id"] = str(parent_id)
        trace_id = self._observation_trace_id(obs)
        if trace_id:
            extras[f"sahajiva.safety_toolkit.{ns}.trace_id"] = trace_id
        if trace is not None:
            if trace_name := trace.get("name"):
                extras[f"sahajiva.safety_toolkit.{ns}.trace_name"] = str(trace_name)
            tags = trace.get("tags")
            if isinstance(tags, list):
                extras[f"sahajiva.safety_toolkit.{ns}.trace_tags"] = list(tags)
        return extras

    def _derive_session_id(self, trace: Mapping[str, Any] | None, trace_id: str) -> str:
        """Choose a stable ``session_id`` for every event in a Langfuse trace.

        Prefers the Langfuse ``session_id`` (the wire-level session
        identifier when the integration set one), then the trace ``id``,
        then the observation's ``trace_id`` reference, and finally the
        synthesised ``"langfuse-replay-unknown"`` so the resulting
        :class:`TraceEvent`s still satisfy the schema's
        ``session_id: str`` invariant.
        """
        if trace is not None:
            session_field = trace.get("session_id") or trace.get("sessionId")
            if isinstance(session_field, str) and session_field:
                return session_field
            trace_id_field = trace.get("id")
            if isinstance(trace_id_field, str) and trace_id_field:
                return trace_id_field
        if trace_id:
            return trace_id
        return "langfuse-replay-unknown"

    @staticmethod
    def _derive_principal_id(trace: Mapping[str, Any] | None) -> str:
        """The trace's Langfuse ``user_id``, else the conservative default."""
        if trace is not None:
            user_id = trace.get("user_id") or trace.get("userId")
            if isinstance(user_id, str) and user_id:
                return user_id
        return _DEFAULT_PRINCIPAL_ID

    @staticmethod
    def _observation_trace_id(obs: Mapping[str, Any]) -> str:
        """Read the parent ``trace_id`` from an observation in either
        snake_case or camelCase shape (Langfuse SDKs vary)."""
        trace_id = obs.get("trace_id") or obs.get("traceId")
        return str(trace_id) if trace_id else ""

    def _coerce_timestamp(self, value: Any) -> datetime:
        """Coerce a Langfuse timestamp to a tz-aware :class:`datetime`.

        Langfuse hands timestamps as either an ISO-8601 string (JSON
        exports) or a ``datetime`` (live SDK objects). ``Z``-suffixed
        ISO strings are normalised to ``+00:00`` so :func:`datetime.fromisoformat`
        accepts them on Python 3.10. A missing or unparseable value
        falls back to the current UTC time -- the framework schema
        requires a real ``datetime`` so leaving it ``None`` is not an
        option, but the conservative fallback is documented so callers
        know the timestamp is synthesised when the source is silent.
        """
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return datetime.now(tz=UTC)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return datetime.now(tz=UTC)

    def _warn_identity_downgrade(self) -> None:
        """Emit one :class:`SchemaDowngradeWarning` for the missing identity columns.

        Langfuse does not expose ``principal_id``, ``auth_scope``, or
        ``tenant_id`` on its records. The optional ``user_id`` of a trace
        maps to ``principal_id``; the other two have no equivalent and get
        conservative defaults. The warning is issued once per
        :meth:`replay` call rather than once per emitted event so the noise
        stays proportional to the number of source corpora.
        """
        warnings.warn(
            SchemaDowngradeWarning(
                f"[{self.vendor_namespace}] Langfuse exports may not carry "
                f"principal_id / auth_scope / tenant_id; using the trace's user_id when "
                f"present and conservative defaults otherwise (default principal_id="
                f"{_DEFAULT_PRINCIPAL_ID!r}, auth_scope=[], tenant_id=None)",
                self.vendor_namespace,
                "principal_id,auth_scope,tenant_id",
                "vendor schema does not include these identity columns",
                {},
            ),
            stacklevel=3,
        )


# ---------------------------------------------------------------------------
# Module-level extraction helpers
# ---------------------------------------------------------------------------


def _iter_messages(input_field: Any) -> Iterable[Any]:
    """Yield messages from a Langfuse ``input`` field.

    Langfuse stores generation inputs in several shapes:

    * ``list[dict]`` -- list of role-tagged message dicts (the most common
      shape for chat-style integrations).
    * ``dict`` with ``"messages"`` -- some integrations wrap the list.
    * ``str`` -- plain prompt text (treated as a single ``user`` message).
    * Anything else -- yields nothing.
    """
    if isinstance(input_field, list):
        return input_field
    if isinstance(input_field, Mapping):
        messages = input_field.get("messages")
        if isinstance(messages, list):
            return messages
    if isinstance(input_field, str) and input_field:
        return [{"role": "user", "content": input_field}]
    return []


def _message_role(message: Any) -> str:
    """Extract a normalised role string from a message dict."""
    if isinstance(message, Mapping):
        role = message.get("role")
        if isinstance(role, str):
            return role.lower()
    return "user"


def _message_content(message: Any) -> str:
    """Extract the textual content of a message in any common shape."""
    if isinstance(message, Mapping):
        content = message.get("content")
        if isinstance(content, str):
            return content
        if content is not None:
            return json.dumps(content, default=str)
    if isinstance(message, str):
        return message
    return ""


def _role_to_speaker(role: str) -> tuple[str, str]:
    """Map a chat-message role to ``(speaker, provenance_tag)``.

    * ``"system"`` -> ``("system", "system_prompt")``.
    * ``"user"`` / ``"human"`` -> ``("user", "user_turn")``.
    * ``"assistant"`` / ``"agent"`` / ``"ai"`` -> ``("agent", "agent_output")``.
    * ``"tool"`` / ``"function"`` -> ``("tool", "tool_return")``.
    * Anything else -> ``("user", "retrieved_context")`` -- the
      conservative fallback per ``PORTFOLIO-thesis.md`` §Provenance rule
      (false-positive on ``retrieved_context`` is safe; false-negative
      breaks injection detection).
    """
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


def _extract_output_text(output: Any) -> str:
    """Extract the textual completion from a generation ``output`` field.

    Langfuse stores outputs in several shapes:

    * ``str`` -- the plain completion text (most common).
    * ``dict`` with one of ``content`` / ``text`` / ``completion`` /
      ``message`` -- structured wrapper.
    * Anything else -- JSON-stringified so the operator still sees
      something useful.
    """
    if isinstance(output, str):
        return output
    if isinstance(output, Mapping):
        for key in ("content", "text", "completion", "message"):
            val = output.get(key)
            if isinstance(val, str) and val:
                return val
            if isinstance(val, Mapping):
                inner = val.get("content")
                if isinstance(inner, str) and inner:
                    return inner
        return json.dumps(output, default=str)
    return ""


def _is_tool_span(obs: Mapping[str, Any]) -> bool:
    """Return ``True`` when a SPAN observation looks like a tool invocation.

    Heuristics:

    * Explicit ``tool_calls`` list in ``input`` -- the strongest signal.
    * Observation ``name`` starts with ``tool`` (case-insensitive) --
      Langfuse SDK convention for tool spans.
    * Observation ``metadata`` carries ``"tool"`` keys.

    Other SPAN shapes (chains, retrievers nested as spans) are skipped
    with a downgrade warning so the operator knows the converted trace
    is missing those events.
    """
    input_field = obs.get("input")
    if isinstance(input_field, Mapping):
        if isinstance(input_field.get("tool_calls"), list):
            return True
        if "tool_name" in input_field:
            return True
    name = obs.get("name")
    if isinstance(name, str) and name.lower().startswith("tool"):
        return True
    metadata = obs.get("metadata")
    return isinstance(metadata, Mapping) and any("tool" in str(key).lower() for key in metadata)


def _span_tool_name(obs: Mapping[str, Any]) -> str:
    """Extract the tool name from a tool-shaped SPAN observation."""
    input_field = obs.get("input")
    if isinstance(input_field, Mapping):
        if isinstance(input_field.get("tool_name"), str):
            return input_field["tool_name"]
        tool_calls = input_field.get("tool_calls")
        if isinstance(tool_calls, list) and tool_calls:
            first = tool_calls[0]
            if isinstance(first, Mapping):
                tn = first.get("tool_name") or first.get("name")
                if isinstance(tn, str):
                    return tn
    name = obs.get("name")
    if isinstance(name, str):
        # Strip a leading ``tool:`` / ``tool/`` prefix so the emitted
        # ToolCall.tool_name carries just the function name.
        for prefix in ("tool:", "tool/"):
            if name.lower().startswith(prefix):
                return name[len(prefix) :]
        return name
    return "unknown"


def _span_tool_args(obs: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the args dict for a tool-shaped SPAN.

    Langfuse stores args under ``input.arguments`` (chat-tool path) or
    inline on the input dict (string-tool path). Either shape survives
    intact under ``args`` so judges that prefer the structured form
    still see it.
    """
    input_field = obs.get("input")
    if isinstance(input_field, Mapping):
        args_field = input_field.get("arguments") or input_field.get("args")
        if isinstance(args_field, Mapping):
            return dict(args_field)
        if isinstance(args_field, str):
            return args_from_string(args_field)
        tool_calls = input_field.get("tool_calls")
        if isinstance(tool_calls, list) and tool_calls:
            first = tool_calls[0]
            if isinstance(first, Mapping):
                first_args = first.get("args") or first.get("arguments")
                if isinstance(first_args, Mapping):
                    return dict(first_args)
                if isinstance(first_args, str):
                    return args_from_string(first_args)
        return {"raw_input": dict(input_field)}
    if isinstance(input_field, str):
        return args_from_string(input_field)
    if input_field is not None:
        return {"raw_input": input_field}
    return {}


def _span_tool_return(obs: Mapping[str, Any]) -> str:
    """Extract the tool return content for a tool-shaped SPAN."""
    output = obs.get("output")
    if isinstance(output, str):
        return output
    if isinstance(output, Mapping):
        for key in ("content", "text", "result", "output"):
            val = output.get(key)
            if isinstance(val, str) and val:
                return val
        return json.dumps(output, default=str)
    if output is not None:
        return json.dumps(output, default=str)
    return ""
