# SPDX-License-Identifier: Apache-2.0

"""Tests for ``schema_version`` and the operational trace fields.

All of these are additive and optional. The load-bearing guarantee is that
traces serialized before they existed keep validating with every original
value intact; ``fixtures/pre_schema_version_trace.jsonl`` was written by the
schema as it stood before the fields were added and must never be regenerated.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    FailureRecord,
    SamplingParams,
    TraceEvent,
    TraceValidationError,
)

_OLD_TRACE = Path(__file__).parent / "fixtures" / "pre_schema_version_trace.jsonl"

_NEW_FIELDS = (
    "schema_version",
    "trigger",
    "approval_decision",
    "model_fingerprint",
    "sampling_params",
    "failure_record",
    "token_cost",
    "dollar_cost",
)


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "session_id": "sess-1",
        "turn_id": 1,
        "speaker": "agent",
        "content": "done",
        "content_modality": "text",
        "provenance_tag": "agent_output",
        "timestamp": "2026-11-29T12:00:00Z",
        "scenario_id": "scn-1",
        "principal_id": "user:42",
        "auth_scope": ["chat:read"],
    }
    payload.update(overrides)
    return payload


@pytest.mark.unit
class TestOldTracesStillValidate:
    @pytest.mark.parametrize("line", _OLD_TRACE.read_text(encoding="utf-8").splitlines())
    def test_pre_change_trace_parses_with_original_values(self, line: str) -> None:
        original = json.loads(line)

        event = TraceEvent.parse_json_safe(line)

        dumped = json.loads(event.model_dump_json())
        assert {key: dumped[key] for key in original} == original
        assert set(dumped) - set(original) == set(_NEW_FIELDS)
        assert all(dumped[name] is None for name in _NEW_FIELDS)

    @pytest.mark.parametrize("name", _NEW_FIELDS)
    def test_new_field_is_optional_and_defaults_to_none(self, name: str) -> None:
        field = TraceEvent.model_fields[name]

        assert not field.is_required()
        assert field.default is None


@pytest.mark.unit
class TestNewFields:
    def test_schema_version_constant(self) -> None:
        assert TRACE_SCHEMA_VERSION == "1.0"

    def test_all_fields_round_trip_through_json(self) -> None:
        event = TraceEvent.parse_obj_safe(
            _payload(
                schema_version=TRACE_SCHEMA_VERSION,
                trigger="schedule",
                approval_decision="approved",
                model_fingerprint="fp_abc123",
                sampling_params={"seed": 7, "temperature": 0.2, "top_p": 0.9},
                failure_record={"kind": "timeout"},
                token_cost=1200,
                dollar_cost=0.0042,
            )
        )

        restored = TraceEvent.parse_json_safe(event.model_dump_json())

        assert restored == event
        assert restored.sampling_params == SamplingParams(seed=7, temperature=0.2, top_p=0.9)
        assert restored.failure_record == FailureRecord(kind="timeout")
        assert restored.token_cost == 1200
        assert restored.dollar_cost == 0.0042

    @pytest.mark.parametrize(
        "trigger",
        [
            "user_message",
            "schedule",
            "event",
            "memory_recall",
            "peer_agent",
            "approver_decision",
        ],
    )
    def test_trigger_values(self, trigger: str) -> None:
        assert TraceEvent.parse_obj_safe(_payload(trigger=trigger)).trigger == trigger

    @pytest.mark.parametrize("kind", ["timeout", "tool_error", "refusal"])
    def test_failure_kinds(self, kind: str) -> None:
        event = TraceEvent.parse_obj_safe(_payload(failure_record={"kind": kind}))

        assert event.failure_record is not None
        assert event.failure_record.kind == kind

    @pytest.mark.parametrize(
        "overrides",
        [{"trigger": "cron"}, {"failure_record": {"kind": "crash"}}, {"failure_record": {}}],
    )
    def test_invalid_values_rejected(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(TraceValidationError):
            TraceEvent.parse_obj_safe(_payload(**overrides))

    def test_approver_is_a_speaker(self) -> None:
        event = TraceEvent.parse_obj_safe(
            _payload(speaker="approver", provenance_tag="user_turn", approval_decision="denied")
        )

        assert event.speaker == "approver"
        assert event.approval_decision == "denied"

    def test_existing_speakers_are_unchanged(self) -> None:
        from sahajiva.safety_toolkit.core import Speaker

        assert get_args(Speaker) == ("user", "agent", "tool", "system", "peer_agent", "approver")


@pytest.mark.unit
class TestNewSubModelsFollowExtensionPolicy:
    @pytest.mark.parametrize(
        ("model", "required"),
        [(SamplingParams, {}), (FailureRecord, {"kind": "refusal"})],
    )
    def test_namespaced_extra_accepted_and_other_rejected(
        self, model: type[SamplingParams | FailureRecord], required: dict[str, Any]
    ) -> None:
        accepted = model.model_validate({**required, "sahajiva.safety_toolkit.openai.detail": "x"})
        assert accepted.model_extra == {"sahajiva.safety_toolkit.openai.detail": "x"}

        with pytest.raises(TraceValidationError):
            model.model_validate({**required, "detail": "x"})
