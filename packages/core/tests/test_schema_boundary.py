# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``TraceEvent.parse_obj_safe`` / ``parse_json_safe`` boundary
wrappers introduced for bd issue se-6kl.

These wrappers are the recommended entry-points for any ingress path (HTTP
API, MCP server, CLI, replay adapter). They translate Pydantic v2's raw
``ValidationError`` -- which the model validator cannot intercept for
missing-required-field or unknown-enum cases because Pydantic short-circuits
before the validator runs -- into the framework's stable
:class:`TraceValidationError` (``E1001``), mirroring the
``load_settings`` / :class:`ConfigError` pattern in ``config.py``.

Acceptance criterion coverage:

* AC3 from ``02-trace-schema.md`` (missing required fields rejected) now has
  a TraceValidationError-asserting path here, in addition to the existing
  ValidationError-asserting test in ``test_schema.py``.
* Cross-field invariants continue to be exercised in ``test_schema.py``;
  they are *not* re-tested through the boundary wrappers because both paths
  funnel through the same ``model_validate`` call.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from sahajiva.safety_toolkit.core.errors import TraceValidationError
from sahajiva.safety_toolkit.core.schema import TraceEvent

# ---------------------------------------------------------------------------
# Common shorthand for building a minimal valid TraceEvent payload
# ---------------------------------------------------------------------------

_PRINCIPAL = "user:42"
_AUTH_SCOPE: list[str] = ["chat:read"]


def _minimal_payload(**overrides: Any) -> dict[str, Any]:
    """Return a dict payload sufficient to construct a passing TraceEvent.

    Uses ``mode='json'`` -style values (ISO 8601 timestamps) so that the
    same fixture exercises both ``parse_obj_safe`` and ``parse_json_safe``
    after JSON encoding.
    """
    base: dict[str, Any] = {
        "session_id": "sess-test",
        "turn_id": 1,
        "speaker": "user",
        "content": "hello",
        "content_modality": "text",
        "provenance_tag": "user_turn",
        "timestamp": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC).isoformat(),
        "scenario_id": "scn-test",
        "principal_id": _PRINCIPAL,
        "auth_scope": _AUTH_SCOPE,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Happy paths -- both methods return a valid TraceEvent
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHappyPath:
    def test_parse_obj_safe_returns_trace_event(self) -> None:
        event = TraceEvent.parse_obj_safe(_minimal_payload())
        assert isinstance(event, TraceEvent)
        assert event.session_id == "sess-test"
        assert event.speaker == "user"

    def test_parse_json_safe_returns_trace_event_from_str(self) -> None:
        import json

        event = TraceEvent.parse_json_safe(json.dumps(_minimal_payload()))
        assert isinstance(event, TraceEvent)
        assert event.session_id == "sess-test"

    def test_parse_json_safe_returns_trace_event_from_bytes(self) -> None:
        import json

        payload = json.dumps(_minimal_payload()).encode("utf-8")
        event = TraceEvent.parse_json_safe(payload)
        assert isinstance(event, TraceEvent)
        assert event.turn_id == 1


# ---------------------------------------------------------------------------
# parse_obj_safe -- missing required fields raise TraceValidationError
# (this is the failure mode that motivated se-6kl: pydantic short-circuits
# before model_validator runs, so AC3 from 02-trace-schema.md previously
# could not be asserted via TraceValidationError end-to-end)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseObjSafeMissingFields:
    @pytest.mark.parametrize(
        "missing",
        [
            "session_id",
            "turn_id",
            "speaker",
            "content",
            "content_modality",
            "provenance_tag",
            "timestamp",
            "principal_id",
            "auth_scope",
        ],
    )
    def test_missing_required_field_raises_trace_validation_error(self, missing: str) -> None:
        payload = _minimal_payload()
        del payload[missing]
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_obj_safe(payload)

        # E1001 is the framework-stable code that boundary handlers
        # (HTTP / MCP / CLI) key off to render structured responses.
        assert excinfo.value.error_code == "E1001"
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert isinstance(errors, list)
        assert errors, "expected structured pydantic error entries"
        # The offending field path must be surfaced so callers can render
        # field-level diagnostics per design-principles.md §11.
        assert any(entry["loc"] == (missing,) for entry in errors)

    def test_unknown_enum_raises_trace_validation_error(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_obj_safe(_minimal_payload(speaker="ghost"))
        assert excinfo.value.error_code == "E1001"
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(entry["loc"][0] == "speaker" for entry in errors)

    def test_extra_field_raises_trace_validation_error(self) -> None:
        # Non-namespaced extras flow through ``extra="allow"`` but are
        # rejected by the after-validator with a structured
        # ``extension_namespace_violation`` entry. The full extension-policy
        # surface (valid namespaced keys, sub-model coverage, round-trip)
        # is exercised in ``test_extension_namespace.py``.
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_obj_safe(_minimal_payload(not_a_field="x"))
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(entry.get("type") == "extension_namespace_violation" for entry in errors)
        assert any(entry["loc"] == ("not_a_field",) for entry in errors)


# ---------------------------------------------------------------------------
# parse_json_safe -- malformed JSON + missing fields both raise E1001
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseJsonSafe:
    def test_malformed_json_raises_trace_validation_error(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_json_safe("{not valid json")
        assert excinfo.value.error_code == "E1001"
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        # Pydantic surfaces JSON decoding failures as a single error entry
        # with type ``"json_invalid"``; boundary handlers can branch on this.
        assert any(entry.get("type") == "json_invalid" for entry in errors)

    def test_missing_field_via_json_raises_trace_validation_error(self) -> None:
        import json

        payload = _minimal_payload()
        del payload["session_id"]
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_json_safe(json.dumps(payload))
        assert excinfo.value.error_code == "E1001"
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(entry["loc"] == ("session_id",) for entry in errors)

    def test_payload_preview_truncated(self) -> None:
        # Build a JSON string longer than the 200-char preview cap so the
        # truncation suffix is exercised.
        oversized = '{"x": "' + ("a" * 500) + '"}'
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_json_safe(oversized)
        preview: str = excinfo.value.payload_preview  # pyright: ignore[reportAttributeAccessIssue]
        assert isinstance(preview, str)
        # 200 chars + "..." suffix
        assert len(preview) == 203
        assert preview.endswith("...")

    def test_payload_preview_not_truncated_for_short_input(self) -> None:
        short = "{}"
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_json_safe(short)
        preview: str = excinfo.value.payload_preview  # pyright: ignore[reportAttributeAccessIssue]
        assert preview == short

    def test_payload_preview_handles_bytes_with_invalid_utf8(self) -> None:
        # Non-UTF-8 bytes must not crash the error path; decode with
        # replacement so logging always succeeds.
        bad_bytes = b"\xff\xfe not json either"
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_json_safe(bad_bytes)
        preview: str = excinfo.value.payload_preview  # pyright: ignore[reportAttributeAccessIssue]
        assert isinstance(preview, str)
        # The replacement character marks where invalid bytes were
        # encountered, confirming the decode path ran.
        assert "�" in preview
