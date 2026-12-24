# SPDX-License-Identifier: Apache-2.0

"""Shared base class for replay adapters and the schema-downgrade warning.

Replay adapters convert traces captured by external observability platforms
(LangSmith, Langfuse, Phoenix, OpenTelemetry GenAI -- see tasks 2 through 5)
into the framework's standard :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent`
shape so downstream judges, scorecard rollups, and storage backends see a
single trace format regardless of source.

The base class is intentionally minimal:

* :class:`ReplayAdapterBase` declares the abstract :meth:`replay` interface
  and provides the :meth:`_to_trace_event` helper that concrete subclasses
  call once per source record. The helper handles the mechanical parts that
  every vendor share -- mapping vendor-specific keys onto standard schema
  keys, parking vendor-specific extras under the ``sahajiva.safety_toolkit.<vendor>``
  extension namespace, and flagging records that carry data the standard
  schema cannot represent via :class:`SchemaDowngradeWarning`.
* :class:`SchemaDowngradeWarning` is a :class:`UserWarning` subclass used
  whenever a replayed record carries information that the current trace
  schema cannot express. Because the trace schema is additive-only (see
  ``CLAUDE.md`` Invariants), the only legitimate downgrade case is the
  reverse direction: a vendor trace whose record format pre-dates -- or
  diverges from -- the current schema and carries fields we cannot map onto
  any standard or namespaced extension slot. Rather than dropping that data
  silently, the helper emits a warning so the caller knows the converted
  trace is lossy.
"""

from __future__ import annotations

import warnings
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar, Final

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    Redactor,
    TraceEvent,
    is_valid_extension_key,
    redact_event,
)

__all__ = [
    "ReplayAdapterBase",
    "SchemaDowngradeWarning",
]


class SchemaDowngradeWarning(UserWarning):
    """Emitted when a replayed record carries data the standard schema cannot represent.

    Replay adapters convert vendor traces into the framework's
    :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` schema. The framework
    schema is **additive-only** (see ``CLAUDE.md`` Invariants), so the only
    legitimate "lossy" case during replay is the reverse direction: a vendor
    record references a since-removed or otherwise unmappable concept that
    cannot be expressed in the current ``TraceEvent``. Rather than dropping
    that data silently, :meth:`ReplayAdapterBase._to_trace_event` emits this
    warning so the caller knows the converted trace omits source data.

    The warning's :attr:`~BaseException.args` carry a human-readable message
    plus structured detail: ``(message, vendor, field_name, reason,
    raw_record)``. Tests and callers that want to inspect the offender
    programmatically can unpack ``args[1:]`` rather than parsing the
    rendered message.
    """


# Default fallback values for ``TraceEvent`` fields that are required on the
# standard schema but commonly absent from older or simplified vendor
# corpora. The base helper applies these only when the subclass's field
# mapping does not supply a value and the raw record does not carry an
# equivalent under any known key -- i.e., the "best-effort" path that lets
# legitimate audit use-cases proceed without forcing every replay corpus to
# back-fill identity columns. ``auth_scope`` is intentionally materialised
# as a fresh empty list per event (see :meth:`ReplayAdapterBase._to_trace_event`)
# so the framework's "list-valued field" invariant holds even when the
# source corpus is silent. See ``overview.md`` decision log.

_DEFAULT_PRINCIPAL_ID: Final[str] = "unknown-replayed"
_DEFAULT_CONTENT_MODALITY: Final[str] = "text"
_DEFAULT_PROVENANCE_TAG: Final[str] = "retrieved_context"

# Session ids the replayers synthesise when the source names no session or trace.
_PLACEHOLDER_SESSION_IDS: Final[frozenset[str]] = frozenset(
    f"{vendor}-replay-unknown" for vendor in ("langfuse", "langsmith", "otel-genai", "phoenix")
)

_REQUIRED_FIELD_DEFAULTS: Final[Mapping[str, Any]] = {
    "principal_id": _DEFAULT_PRINCIPAL_ID,
    "auth_scope": [],
    "content_modality": _DEFAULT_CONTENT_MODALITY,
    "provenance_tag": _DEFAULT_PROVENANCE_TAG,
}


class ReplayAdapterBase(ABC):
    """Base class shared by every vendor-specific replay adapter.

    Concrete subclasses live in sibling modules (one per vendor; see tasks 2
    through 5 of the ``adapters-replay`` component spec). Each subclass:

    1. Sets the :attr:`vendor_namespace` class attribute to its short vendor
       name -- the value used as the second segment of every
       ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key. The name must be
       a lowercase identifier so it satisfies
       :func:`sahajiva.safety_toolkit.core.is_valid_extension_key`.
    2. Implements :meth:`replay`, iterating the vendor's source format and
       yielding one :class:`TraceEvent` per record. The implementation
       typically calls :meth:`_to_trace_event` once per record to perform
       the mechanical mapping.
    """

    vendor_namespace: ClassVar[str]
    """Short vendor identifier used as the second segment of every
    ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key produced by this
    replayer (for example ``"langsmith"``, ``"langfuse"``, ``"phoenix"``,
    ``"otel_genai"``). Subclasses must override; values must satisfy
    :func:`sahajiva.safety_toolkit.core.is_valid_extension_key` once combined with
    a field segment.
    """

    # Class-level default so subclasses that never call ``__init__`` still work.
    _redactor: Redactor | None = None

    def __init__(self, *, redactor: Redactor | None = None) -> None:
        """Optionally redact everything this replayer emits.

        With a ``redactor``, the content of every replayed event is passed
        through it (see :func:`sahajiva.safety_toolkit.core.redact_event`), as are a
        ``principal_id`` and ``session_id`` taken from the source, and downgrade
        warnings no longer attach or quote source records. Events sharing a
        source ``session_id`` share one redacted id for the life of this
        replayer. A failing hook raises
        :class:`~sahajiva.safety_toolkit.core.AdapterError`.
        """
        self._redactor = redactor
        self._redacted_session_ids: dict[str, str] = {}

    @abstractmethod
    def replay(self, source: Any) -> Iterable[TraceEvent]:
        """Iterate ``source`` and yield one :class:`TraceEvent` per record.

        The shape of ``source`` is vendor-specific (a vendor SDK client, a
        path to a JSONL export, a list of dicts, ...). Subclasses document
        the accepted shapes in their own docstrings.
        """

    def _to_trace_event(
        self,
        raw_record: Mapping[str, Any],
        *,
        field_mapping: Mapping[str, str],
        unmappable_fields: Iterable[str] = (),
        extras: Mapping[str, Any] | None = None,
    ) -> TraceEvent:
        """Convert one vendor record into a validated :class:`TraceEvent`.

        Args:
            raw_record: One record from the source corpus, already parsed
                into a mapping (the vendor-specific deserialisation lives
                in the subclass's :meth:`replay`).
            field_mapping: Vendor-key -> standard-schema-key map. Every
                key in ``raw_record`` that is *not* listed in
                ``field_mapping`` or ``unmappable_fields`` is forwarded as
                a vendor extension under
                ``sahajiva.safety_toolkit.<vendor_namespace>.<key>``. Keys whose
                vendor name cannot be combined into a valid extension key
                are also reported via :class:`SchemaDowngradeWarning`.
            unmappable_fields: Vendor keys that the framework schema
                cannot express (typically because the concept was removed
                from the standard or diverged from the vendor's). Each
                key listed here triggers a :class:`SchemaDowngradeWarning`
                describing the loss and the offending value, then the
                field is dropped from the resulting event.
            extras: Additional namespaced keys to attach to the produced
                event (already namespaced; validated against
                :func:`is_valid_extension_key`). Useful for synthesised
                values such as the source-vendor name itself or a
                replay-batch identifier.

        Returns:
            A fully validated :class:`TraceEvent`. Validation runs through
            Pydantic so any cross-field invariant violation surfaces as
            :class:`~sahajiva.safety_toolkit.core.errors.TraceValidationError`
            from the caller's perspective.

        Raises:
            TraceValidationError: When the mapped record fails the
                standard schema's invariant checks (missing required field
                after defaults, illegal speaker/tool-call combination,
                ...). The exception's ``errors`` payload lists every
                offending field so the caller can surface them all at
                once.
        """
        unmappable_set = frozenset(unmappable_fields)
        mapped: dict[str, Any] = {}

        for vendor_key, value in raw_record.items():
            if vendor_key in unmappable_set:
                self._emit_downgrade(
                    field_name=vendor_key,
                    reason="field is not representable in the current TraceEvent schema",
                    raw_record=raw_record,
                )
                continue

            standard_key = field_mapping.get(vendor_key)
            if standard_key is not None:
                mapped[standard_key] = value
                continue

            extension_key = f"sahajiva.safety_toolkit.{self.vendor_namespace}.{vendor_key}"
            if not is_valid_extension_key(extension_key):
                self._emit_downgrade(
                    field_name=vendor_key,
                    reason=(
                        f"vendor key cannot be combined with namespace "
                        f"{self.vendor_namespace!r} into a valid extension key"
                    ),
                    raw_record=raw_record,
                )
                continue
            mapped[extension_key] = value

        if extras is not None:
            for extension_key, value in extras.items():
                if not is_valid_extension_key(extension_key):
                    self._emit_downgrade(
                        field_name=extension_key,
                        reason="caller-supplied extra is not a valid extension key",
                        raw_record=raw_record,
                    )
                    continue
                mapped[extension_key] = value

        # Apply conservative defaults for required-but-missing fields. The
        # ``auth_scope`` default is materialised fresh per event so callers
        # cannot mutate the shared sentinel via the produced TraceEvent.
        if "principal_id" not in mapped:
            mapped["principal_id"] = _DEFAULT_PRINCIPAL_ID
        if "auth_scope" not in mapped:
            mapped["auth_scope"] = []
        if "content_modality" not in mapped:
            mapped["content_modality"] = _DEFAULT_CONTENT_MODALITY
        if "provenance_tag" not in mapped:
            mapped["provenance_tag"] = _DEFAULT_PROVENANCE_TAG
        if "schema_version" not in mapped:
            mapped["schema_version"] = TRACE_SCHEMA_VERSION

        event = TraceEvent.parse_obj_safe(mapped)
        return event if self._redactor is None else self._redact(event, self._redactor)

    def _redact(self, event: TraceEvent, redactor: Redactor) -> TraceEvent:
        redacted = redact_event(event, redactor)
        # Replayed identifiers are source data (often a user's email), unlike
        # the caller-supplied ones of a live adapter.
        updates: dict[str, str] = {}
        if event.principal_id != _DEFAULT_PRINCIPAL_ID:
            updates["principal_id"] = self._redact_identifier(event, event.principal_id, redactor)
        if event.session_id not in _PLACEHOLDER_SESSION_IDS:
            # Remembered so a hook that varies its answer cannot split a session.
            session_id = self._redacted_session_ids.get(event.session_id)
            if session_id is None:
                session_id = self._redact_identifier(event, event.session_id, redactor)
                self._redacted_session_ids[event.session_id] = session_id
            updates["session_id"] = session_id
        return redacted.model_copy(update=updates)

    @staticmethod
    def _redact_identifier(event: TraceEvent, value: str, redactor: Redactor) -> str:
        # redact_event leaves identifiers alone, so offer the value as content.
        return redact_event(event.model_copy(update={"content": value}), redactor).content

    def _emit_downgrade(
        self,
        *,
        field_name: str,
        reason: str,
        raw_record: Mapping[str, Any],
    ) -> None:
        """Emit a :class:`SchemaDowngradeWarning` for one lossy field.

        Args:
            field_name: The vendor key (or proposed extension key) that
                could not be represented.
            reason: Short, human-readable explanation of why the field is
                lossy. Surfaces directly in the warning message.
            raw_record: The full source record. Attached to the warning's
                ``args`` so callers that inspect warnings programmatically
                can correlate against the offender.
        """
        message = f"[{self.vendor_namespace}] field {field_name!r} dropped during replay: {reason}"
        warnings.warn(
            SchemaDowngradeWarning(
                message,
                self.vendor_namespace,
                field_name,
                reason,
                self._warning_record(raw_record),
            ),
            stacklevel=3,
        )

    def _warning_record(self, raw_record: Mapping[str, Any]) -> dict[str, Any]:
        """The source record to attach to a warning; withheld when redacting.

        Rendering a warning prints its arguments, so an attached record would
        put unredacted content into logs.
        """
        return {} if self._redactor is not None else dict(raw_record)
