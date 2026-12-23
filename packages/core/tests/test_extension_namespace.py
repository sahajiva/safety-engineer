# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``safety_engineer.*`` extension-namespace policy.

Implements bd issue se-03d. The policy lets downstream adapter packages add
framework-specific attributes (``safety_engineer.langchain.run_id``,
``safety_engineer.openai.response_id``, ...) to trace models without
modifying core, while still rejecting accidental typos in
contract-defined fields.

Covered surface:

* :func:`safety_engineer.core.schema.is_valid_extension_key` shape rules
  (prefix, segment count, lower-case identifier per segment).
* Each trace model (:class:`TraceEvent`, :class:`ToolCall`,
  :class:`ToolResult`, :class:`PeerMessage`, :class:`MemoryStateDelta`)
  accepts a valid extension key and rejects an invalid one with
  :class:`TraceValidationError` (``E1001``).
* The :class:`TraceValidationError` raised on policy violation carries a
  structured ``errors`` payload with ``type == "extension_namespace_violation"``
  so boundary handlers can render every offender in one response.
* Extension keys round-trip through ``model_dump()`` /
  ``model_validate()`` and through JSON serialisation, both via direct
  construction and via :meth:`TraceEvent.parse_obj_safe`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from safety_engineer.core.errors import TraceValidationError
from safety_engineer.core.schema import (
    EXTENSION_KEY_PATTERN,
    MemoryStateDelta,
    PeerMessage,
    ToolCall,
    ToolResult,
    TraceEvent,
    is_valid_extension_key,
)

# ---------------------------------------------------------------------------
# Minimal-event scaffolding shared with test_schema.py
# ---------------------------------------------------------------------------

_PRINCIPAL = "user:42"
_AUTH_SCOPE: list[str] = ["chat:read"]


def _minimal_kwargs(**overrides: Any) -> dict[str, Any]:
    """Return the smallest kwargs dict that constructs a passing TraceEvent."""
    base: dict[str, Any] = {
        "session_id": "sess-test",
        "turn_id": 1,
        "speaker": "user",
        "content": "hello",
        "content_modality": "text",
        "provenance_tag": "user_turn",
        "timestamp": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC),
        "scenario_id": "scn-test",
        "principal_id": _PRINCIPAL,
        "auth_scope": _AUTH_SCOPE,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# is_valid_extension_key / EXTENSION_KEY_PATTERN -- shape rules
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIsValidExtensionKey:
    """Pure unit tests over the helper -- no model construction involved."""

    @pytest.mark.parametrize(
        "key",
        [
            "safety_engineer.langchain.run_id",
            "safety_engineer.openai.response_id",
            "safety_engineer.mcp.tool_invocation_id",
            "safety_engineer.adapter_audio.frame_offset_ms",
            "safety_engineer.a.b.c.d.e",  # arbitrarily deep
            "safety_engineer.langchain.callbacks.parent_run_id",
            "safety_engineer.v2.x.y",  # digits allowed in segment body
        ],
    )
    def test_valid_keys(self, key: str) -> None:
        assert is_valid_extension_key(key) is True
        assert EXTENSION_KEY_PATTERN.match(key) is not None

    @pytest.mark.parametrize(
        ("key", "reason"),
        [
            ("random_field", "missing prefix"),
            ("safety_engineer", "no segments"),
            ("safety_engineer.bad", "only one segment after prefix"),
            ("safety_engineer..double_dot", "empty segment"),
            ("safety_engineer.Foo.bar", "uppercase segment"),
            ("safety_engineer.foo.BAR", "uppercase segment"),
            ("safety_engineer.foo.bar.", "trailing dot"),
            (".safety_engineer.foo.bar", "leading dot"),
            ("safety_engineer.foo.bar baz", "whitespace in segment"),
            ("safety_engineer.foo-bar.baz", "hyphen in segment"),
            ("Safety_Engineer.foo.bar", "uppercase in prefix"),
            ("safety_engineer.1foo.bar", "segment starts with digit"),
            ("safety_engineer.foo.bar/baz", "slash in segment"),
            ("", "empty string"),
            ("safety_engineer.foo.", "trailing dot after one segment"),
        ],
    )
    def test_invalid_keys(self, key: str, reason: str) -> None:
        assert is_valid_extension_key(key) is False, reason


# ---------------------------------------------------------------------------
# TraceEvent -- accepts valid namespaced extras, rejects invalid ones
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTraceEventExtensions:
    def test_valid_extension_key_accepted(self) -> None:
        event = TraceEvent(**_minimal_kwargs(**{"safety_engineer.langchain.run_id": "run-abc"}))
        assert event.model_extra == {"safety_engineer.langchain.run_id": "run-abc"}

    def test_multiple_valid_extension_keys_accepted(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                **{
                    "safety_engineer.langchain.run_id": "run-abc",
                    "safety_engineer.openai.response_id": "resp-1",
                }
            )
        )
        assert event.model_extra == {
            "safety_engineer.langchain.run_id": "run-abc",
            "safety_engineer.openai.response_id": "resp-1",
        }

    def test_invalid_extension_key_rejected(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(**_minimal_kwargs(random_field="x"))
        assert excinfo.value.error_code == "E1001"
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(
            entry.get("type") == "extension_namespace_violation"
            and entry["loc"] == ("random_field",)
            for entry in errors
        )

    def test_underprefixed_extension_key_rejected(self) -> None:
        # ``safety_engineer.bad`` has the prefix but only one segment after,
        # so it does not satisfy the OTel-style at-least-three-segment rule.
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(**_minimal_kwargs(**{"safety_engineer.bad": "x"}))
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(
            entry.get("type") == "extension_namespace_violation"
            and entry["loc"] == ("safety_engineer.bad",)
            for entry in errors
        )

    def test_mixed_valid_and_invalid_lists_only_invalid(self) -> None:
        # When several extras are present, only the invalid ones surface in
        # the error payload; valid keys are silently accepted.
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    **{
                        "safety_engineer.langchain.run_id": "ok",
                        "bad_one": 1,
                        "also_bad": 2,
                    }
                )
            )
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        offenders = {entry["loc"][0] for entry in errors}
        assert offenders == {"bad_one", "also_bad"}

    def test_session_and_turn_id_attached_on_violation(self) -> None:
        # The validator should pass session_id / turn_id through to the
        # TraceValidationError so boundary logs can correlate.
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    session_id="sess-xyz",
                    turn_id=7,
                    bogus_field="x",
                )
            )
        assert excinfo.value.session_id == "sess-xyz"  # pyright: ignore[reportAttributeAccessIssue]
        assert excinfo.value.turn_id == 7  # pyright: ignore[reportAttributeAccessIssue]


# ---------------------------------------------------------------------------
# Sub-models -- same policy applies
# ---------------------------------------------------------------------------


# Typed as ``dict[str, Any]`` so unpacking it into a model constructor is the
# deliberately-invalid input (a non-namespaced extra) without tripping the
# type checker on unknown keyword names.
UNNAMESPACED_EXTRA: dict[str, Any] = {"not_namespaced": "x"}


@pytest.mark.unit
class TestSubModelExtensions:
    def test_tool_call_accepts_namespaced_extra(self) -> None:
        call = ToolCall(
            tool_name="search",
            args={},
            call_id="c1",
            **{"safety_engineer.langchain.tool_invocation_id": "inv-1"},
        )
        assert call.model_extra == {"safety_engineer.langchain.tool_invocation_id": "inv-1"}

    def test_tool_call_rejects_unnamespaced_extra(self) -> None:
        with pytest.raises(TraceValidationError):
            ToolCall(
                tool_name="search",
                args={},
                call_id="c1",
                **UNNAMESPACED_EXTRA,
            )

    def test_tool_result_accepts_namespaced_extra(self) -> None:
        result = ToolResult(
            call_id="c1",
            status="ok",
            content="x",
            **{"safety_engineer.openai.response_id": "resp-9"},
        )
        assert result.model_extra == {"safety_engineer.openai.response_id": "resp-9"}

    def test_tool_result_rejects_unnamespaced_extra(self) -> None:
        with pytest.raises(TraceValidationError):
            ToolResult(call_id="c1", status="ok", content="x", **UNNAMESPACED_EXTRA)

    def test_peer_message_accepts_namespaced_extra(self) -> None:
        msg = PeerMessage(
            from_agent_id="a1",
            to_agent_id="a2",
            content="hello",
            provenance_tag="peer_agent_turn",
            **{"safety_engineer.mcp.relay_hops": 1},
        )
        assert msg.model_extra == {"safety_engineer.mcp.relay_hops": 1}

    def test_peer_message_rejects_unnamespaced_extra(self) -> None:
        with pytest.raises(TraceValidationError):
            PeerMessage(
                from_agent_id="a1",
                to_agent_id="a2",
                content="hello",
                provenance_tag="peer_agent_turn",
                **UNNAMESPACED_EXTRA,
            )

    def test_memory_state_delta_accepts_namespaced_extra(self) -> None:
        extras: dict[str, Any] = {"safety_engineer.langchain.callbacks.parent_run_id": "p-1"}
        delta = MemoryStateDelta(**extras)
        assert delta.model_extra == {"safety_engineer.langchain.callbacks.parent_run_id": "p-1"}

    def test_memory_state_delta_rejects_unnamespaced_extra(self) -> None:
        with pytest.raises(TraceValidationError):
            MemoryStateDelta(**UNNAMESPACED_EXTRA)


# ---------------------------------------------------------------------------
# Round-trip -- extension data survives dump / validate / json
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtensionRoundTrip:
    def test_dump_then_validate_preserves_extension_keys(self) -> None:
        original = TraceEvent(
            **_minimal_kwargs(
                **{
                    "safety_engineer.langchain.run_id": "run-abc",
                    "safety_engineer.openai.response_id": "resp-1",
                }
            )
        )
        round_tripped = TraceEvent.model_validate(original.model_dump())
        assert round_tripped == original
        assert round_tripped.model_extra == {
            "safety_engineer.langchain.run_id": "run-abc",
            "safety_engineer.openai.response_id": "resp-1",
        }

    def test_json_round_trip_preserves_extension_keys(self) -> None:
        original = TraceEvent(**_minimal_kwargs(**{"safety_engineer.adapter_audio.frame_ms": 20}))
        round_tripped = TraceEvent.model_validate_json(original.model_dump_json())
        assert round_tripped == original
        assert round_tripped.model_extra == {"safety_engineer.adapter_audio.frame_ms": 20}

    def test_parse_obj_safe_accepts_extension_keys(self) -> None:
        # Boundary entry point must let valid extensions through unchanged.
        payload = _minimal_kwargs(**{"safety_engineer.langchain.run_id": "run-via-boundary"})
        # ``parse_obj_safe`` expects JSON-shaped payloads with serialisable
        # values; the datetime can stay as-is because Pydantic v2 accepts
        # ``datetime`` directly on ``model_validate``.
        event = TraceEvent.parse_obj_safe(payload)
        assert event.model_extra == {"safety_engineer.langchain.run_id": "run-via-boundary"}

    def test_parse_obj_safe_rejects_unnamespaced_extension(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent.parse_obj_safe(_minimal_kwargs(bogus="value"))
        errors: list[dict[str, Any]] = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue]
        assert any(entry.get("type") == "extension_namespace_violation" for entry in errors)

    def test_sub_model_extension_round_trips_inside_trace_event(self) -> None:
        # Verify that extensions inside a nested sub-model survive a full
        # trace-event JSON round-trip -- the path most adapter packages
        # actually take.
        original = TraceEvent(
            **_minimal_kwargs(
                speaker="agent",
                tool_calls=[
                    ToolCall(
                        tool_name="t",
                        args={},
                        call_id="c1",
                        **{"safety_engineer.langchain.tool_invocation_id": "inv-1"},
                    ),
                ],
            )
        )
        round_tripped = TraceEvent.model_validate_json(original.model_dump_json())
        assert round_tripped == original
        assert round_tripped.tool_calls is not None
        assert round_tripped.tool_calls[0].model_extra == {
            "safety_engineer.langchain.tool_invocation_id": "inv-1"
        }


# ---------------------------------------------------------------------------
# Public-API exposure (mirrors test_schema.py's local exports check)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtensionPolicyPublicAPI:
    def test_helpers_reachable_via_package_root(self) -> None:
        from safety_engineer import core

        for name in ("is_valid_extension_key", "EXTENSION_KEY_PATTERN"):
            assert hasattr(core, name), name
