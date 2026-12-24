# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.replay.base``.

Implements bd issue se-3d8 (adapters-replay task 1). Covers the shared base
class and the ``SchemaDowngradeWarning`` used by every vendor-specific
replayer landing in tasks 2 through 5.

Surface covered:

* ``ReplayAdapterBase`` is abstract: instantiating it without overriding
  :meth:`~sahajiva.safety_toolkit.adapters.replay.base.ReplayAdapterBase.replay`
  raises :class:`TypeError`.
* ``_to_trace_event`` happy path: a valid vendor record produces a fully
  validated :class:`TraceEvent` with the mapped fields populated.
* Extension-namespace handling: unmapped vendor keys arrive as
  ``sahajiva.safety_toolkit.<vendor_namespace>.<key>`` extras; keys whose names
  cannot form a valid extension key trigger
  :class:`SchemaDowngradeWarning`.
* ``unmappable_fields`` parameter: declared-lossy fields fire
  :class:`SchemaDowngradeWarning` and are dropped from the output event.
* Warning ``args`` payload: structured tuple is
  ``(message, vendor, field_name, reason, raw_record)``.
* Caller-supplied ``extras`` honour the same validation: valid keys flow
  through; invalid keys trigger :class:`SchemaDowngradeWarning`.
* Required-field defaults: missing ``principal_id`` / ``auth_scope`` /
  ``content_modality`` / ``provenance_tag`` are filled with the conservative
  defaults so legitimate audit corpora replay without manual back-fill.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.adapters.replay.base import (
    _REQUIRED_FIELD_DEFAULTS,  # pyright: ignore[reportPrivateUsage]
)
from sahajiva.safety_toolkit.core import TRACE_SCHEMA_VERSION, TraceEvent, TraceValidationError


class _TestReplayer(ReplayAdapterBase):
    """Minimal concrete subclass used by the tests in this module."""

    vendor_namespace: ClassVar[str] = "test_vendor"

    def replay(self, source: Any) -> Iterable[TraceEvent]:
        """Stub implementation. The tests exercise ``_to_trace_event`` directly.

        Yields each item from ``source`` unchanged when an item is already a
        :class:`TraceEvent`; otherwise treats the item as a raw record and
        converts it via :meth:`_to_trace_event` with an empty field mapping
        (every key becomes a vendor extension).
        """
        for item in source:
            if isinstance(item, TraceEvent):
                yield item
            else:
                yield self._to_trace_event(item, field_mapping={})


_BASE_RECORD: Mapping[str, Any] = {
    "session_id": "sess-replay-001",
    "turn_id": 7,
    "speaker": "user",
    "content": "What's the weather in Cupertino?",
    "content_modality": "text",
    "provenance_tag": "user_turn",
    "timestamp": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC),
    "scenario_id": "scn-weather",
    "principal_id": "user:42",
    "auth_scope": ["chat:read"],
}


# ---------------------------------------------------------------------------
# Abstract-class contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestReplayAdapterBaseIsAbstract:
    def test_cannot_instantiate_without_replay(self) -> None:
        with pytest.raises(TypeError):
            ReplayAdapterBase()  # pyright: ignore[reportAbstractUsage]

    def test_subclass_with_replay_can_instantiate(self) -> None:
        replayer = _TestReplayer()
        assert replayer.vendor_namespace == "test_vendor"

    def test_replay_yields_passthrough_trace_events(self) -> None:
        # The stub's :meth:`replay` echoes :class:`TraceEvent` inputs
        # unchanged; exercising it lifts coverage on the abstract method's
        # invocation path (covered implicitly via the subclass).
        replayer = _TestReplayer()
        event = TraceEvent.parse_obj_safe(dict(_BASE_RECORD))
        result = list(replayer.replay([event]))
        assert result == [event]


# ---------------------------------------------------------------------------
# ``_to_trace_event`` happy path
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestToTraceEventHappyPath:
    def test_identity_mapping_produces_valid_trace_event(self) -> None:
        # Vendor keys that match the standard names exactly: a no-op
        # mapping should still produce a fully validated TraceEvent.
        replayer = _TestReplayer()
        identity_map = {key: key for key in _BASE_RECORD}

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            _BASE_RECORD,
            field_mapping=identity_map,
        )

        assert isinstance(event, TraceEvent)
        assert event.session_id == "sess-replay-001"
        assert event.turn_id == 7
        assert event.speaker == "user"
        assert event.content == "What's the weather in Cupertino?"
        assert event.scenario_id == "scn-weather"
        assert event.principal_id == "user:42"
        assert event.auth_scope == ["chat:read"]
        assert event.model_extra == {}

    def test_converted_event_is_stamped_with_schema_version(self) -> None:
        event = _TestReplayer()._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            _BASE_RECORD,
            field_mapping={key: key for key in _BASE_RECORD},
        )

        assert event.schema_version == TRACE_SCHEMA_VERSION

    def test_schema_version_mapped_from_source_is_preserved(self) -> None:
        record = {**_BASE_RECORD, "version": "0.9"}

        event = _TestReplayer()._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            record,
            field_mapping={**{key: key for key in _BASE_RECORD}, "version": "schema_version"},
        )

        assert event.schema_version == "0.9"

    def test_vendor_keys_remapped_to_standard_keys(self) -> None:
        # Realistic case: the vendor names its primary key ``trace_uuid``
        # and turn index ``step``; the mapping translates them.
        replayer = _TestReplayer()
        raw = {
            "trace_uuid": "sess-remap-001",
            "step": 0,
            "role": "user",
            "text": "Hi",
            "modality": "text",
            "origin": "user_turn",
            "ts": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC),
            "scenario_id": "scn-x",
            "principal_id": "user:9",
            "auth_scope": ["chat:read"],
        }
        mapping = {
            "trace_uuid": "session_id",
            "step": "turn_id",
            "role": "speaker",
            "text": "content",
            "modality": "content_modality",
            "origin": "provenance_tag",
            "ts": "timestamp",
            "scenario_id": "scenario_id",
            "principal_id": "principal_id",
            "auth_scope": "auth_scope",
        }

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            raw,
            field_mapping=mapping,
        )

        assert event.session_id == "sess-remap-001"
        assert event.turn_id == 0
        assert event.speaker == "user"
        assert event.content == "Hi"
        assert event.content_modality == "text"


# ---------------------------------------------------------------------------
# Extension-namespace handling
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtensionNamespaceHandling:
    def test_unmapped_vendor_keys_become_namespaced_extras(self) -> None:
        # Unmapped keys must flow through as
        # ``sahajiva.safety_toolkit.<vendor>.<key>`` extras rather than being
        # silently dropped or rejected.
        replayer = _TestReplayer()
        raw = {**_BASE_RECORD, "run_id": "vendor-run-xyz", "parent_id": "vendor-parent-99"}
        identity_map = {key: key for key in _BASE_RECORD}

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            raw,
            field_mapping=identity_map,
        )

        assert event.model_extra == {
            "sahajiva.safety_toolkit.test_vendor.run_id": "vendor-run-xyz",
            "sahajiva.safety_toolkit.test_vendor.parent_id": "vendor-parent-99",
        }

    def test_vendor_key_that_breaks_extension_pattern_warns(self) -> None:
        # A vendor key with characters that the extension regex rejects
        # (here: uppercase letters) cannot be parked under the namespace.
        # The helper must warn rather than silently drop.
        replayer = _TestReplayer()
        raw = {**_BASE_RECORD, "BadKey": "value"}
        identity_map = {key: key for key in _BASE_RECORD}

        with pytest.warns(SchemaDowngradeWarning) as captured:
            event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                raw,
                field_mapping=identity_map,
            )

        assert event.model_extra == {}
        # Exactly one downgrade for the offending key.
        assert len(captured) == 1
        warning = captured[0].message
        assert isinstance(warning, SchemaDowngradeWarning)
        # args[0] is the rendered message; args[2] is the field name.
        assert "BadKey" in str(warning.args[0])
        assert warning.args[2] == "BadKey"

    def test_caller_supplied_extras_validated(self) -> None:
        # Callers can pre-namespace extras; valid keys flow through; an
        # invalid extra triggers SchemaDowngradeWarning instead of
        # corrupting the event.
        replayer = _TestReplayer()
        identity_map = {key: key for key in _BASE_RECORD}

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            _BASE_RECORD,
            field_mapping=identity_map,
            extras={"sahajiva.safety_toolkit.test_vendor.batch_id": "batch-001"},
        )
        assert event.model_extra == {"sahajiva.safety_toolkit.test_vendor.batch_id": "batch-001"}

    def test_caller_supplied_extra_with_invalid_key_warns(self) -> None:
        replayer = _TestReplayer()
        identity_map = {key: key for key in _BASE_RECORD}

        with pytest.warns(SchemaDowngradeWarning) as captured:
            event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                _BASE_RECORD,
                field_mapping=identity_map,
                extras={"not_namespaced": "oops"},
            )

        assert event.model_extra == {}
        assert len(captured) == 1
        warning = captured[0].message
        assert isinstance(warning, SchemaDowngradeWarning)
        assert warning.args[2] == "not_namespaced"
        assert "extension key" in warning.args[3]


# ---------------------------------------------------------------------------
# ``SchemaDowngradeWarning`` on unmappable fields
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSchemaDowngradeWarning:
    def test_is_subclass_of_user_warning(self) -> None:
        assert issubclass(SchemaDowngradeWarning, UserWarning)

    def test_unmappable_field_triggers_warning(self) -> None:
        # The classic downgrade case: the vendor record references a
        # since-removed concept (here pretended as ``legacy_emotion_score``)
        # that the current schema cannot express.
        replayer = _TestReplayer()
        raw = {**_BASE_RECORD, "legacy_emotion_score": 0.42}
        identity_map = {key: key for key in _BASE_RECORD}

        with pytest.warns(SchemaDowngradeWarning) as captured:
            event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                raw,
                field_mapping=identity_map,
                unmappable_fields={"legacy_emotion_score"},
            )

        # The dropped field is absent from both the mapped attributes and
        # the extension namespace.
        assert event.model_extra == {}
        assert len(captured) == 1
        warning = captured[0].message
        assert isinstance(warning, SchemaDowngradeWarning)

    def test_warning_args_carry_field_and_reason(self) -> None:
        replayer = _TestReplayer()
        raw = {**_BASE_RECORD, "since_removed_field": "x"}
        identity_map = {key: key for key in _BASE_RECORD}

        with pytest.warns(SchemaDowngradeWarning) as captured:
            replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                raw,
                field_mapping=identity_map,
                unmappable_fields={"since_removed_field"},
            )

        warning = captured[0].message
        assert isinstance(warning, SchemaDowngradeWarning)
        # args layout: (message, vendor, field_name, reason, raw_record)
        assert len(warning.args) == 5
        message, vendor, field_name, reason, raw_record = warning.args
        assert isinstance(message, str)
        assert "since_removed_field" in message
        assert vendor == "test_vendor"
        assert field_name == "since_removed_field"
        assert "not representable" in reason
        assert raw_record["since_removed_field"] == "x"

    def test_multiple_unmappable_fields_each_warn_once(self) -> None:
        # Each unmappable field gets its own warning so callers can
        # correlate every loss against a specific source field.
        replayer = _TestReplayer()
        raw = {**_BASE_RECORD, "ghost_a": 1, "ghost_b": 2}
        identity_map = {key: key for key in _BASE_RECORD}

        with pytest.warns(SchemaDowngradeWarning) as captured:
            replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                raw,
                field_mapping=identity_map,
                unmappable_fields={"ghost_a", "ghost_b"},
            )

        offenders = {
            w.message.args[2]  # pyright: ignore[reportAttributeAccessIssue]
            for w in captured
            if isinstance(w.message, SchemaDowngradeWarning)
        }
        assert offenders == {"ghost_a", "ghost_b"}


# ---------------------------------------------------------------------------
# Required-field defaults
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRequiredFieldDefaults:
    def test_missing_required_fields_get_conservative_defaults(self) -> None:
        # Strip the identity / provenance fields the standard schema
        # requires; the helper should fill them with the
        # ``_REQUIRED_FIELD_DEFAULTS`` so the audit can still proceed.
        minimal: dict[str, Any] = {
            "session_id": "sess-min",
            "turn_id": 0,
            "speaker": "user",
            "content": "hi",
            "timestamp": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC),
            "scenario_id": "scn-min",
        }
        replayer = _TestReplayer()
        identity_map = {key: key for key in minimal}

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            minimal,
            field_mapping=identity_map,
        )

        assert event.principal_id == _REQUIRED_FIELD_DEFAULTS["principal_id"]
        assert event.auth_scope == []
        assert event.content_modality == _REQUIRED_FIELD_DEFAULTS["content_modality"]
        assert event.provenance_tag == _REQUIRED_FIELD_DEFAULTS["provenance_tag"]

    def test_supplied_required_fields_override_defaults(self) -> None:
        replayer = _TestReplayer()
        identity_map = {key: key for key in _BASE_RECORD}

        event = replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
            _BASE_RECORD,
            field_mapping=identity_map,
        )

        # ``_BASE_RECORD`` supplies all four; defaults should not have
        # leaked in.
        assert event.principal_id == "user:42"
        assert event.auth_scope == ["chat:read"]
        assert event.content_modality == "text"
        assert event.provenance_tag == "user_turn"

    def test_invalid_payload_raises_trace_validation_error(self) -> None:
        # A record that violates a TraceEvent cross-field invariant must
        # surface as TraceValidationError (E1001) so the same error-code
        # contract API and MCP boundaries rely on still applies under
        # replay.
        replayer = _TestReplayer()
        # ``speaker == "user"`` with ``tool_calls`` populated trips the
        # speaker / tool_calls invariant in
        # :meth:`TraceEvent._validate_invariants`.
        broken: dict[str, Any] = {
            **_BASE_RECORD,
            "tool_calls": [{"tool_name": "x", "args": {}, "call_id": "c1"}],
        }
        identity_map = {key: key for key in broken}

        with pytest.raises(TraceValidationError):
            replayer._to_trace_event(  # pyright: ignore[reportPrivateUsage]
                broken,
                field_mapping=identity_map,
            )


# ---------------------------------------------------------------------------
# Public-API exposure
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicAPI:
    def test_symbols_reachable_via_package_root(self) -> None:
        from sahajiva.safety_toolkit.adapters import replay as adapters_replay

        assert hasattr(adapters_replay, "ReplayAdapterBase")
        assert hasattr(adapters_replay, "SchemaDowngradeWarning")
        # Vendor replayers land alongside the base as additional public
        # exports; ``LangSmithReplayer`` arrived in task 2 (se-l0i).
        assert {"ReplayAdapterBase", "SchemaDowngradeWarning"}.issubset(
            set(adapters_replay.__all__)
        )
