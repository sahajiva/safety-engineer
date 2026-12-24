# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``sahajiva.safety_toolkit.core.schema`` trace schema models.

Covers acceptance criteria 1-9 from
``docs/superpowers/specs/components/core/02-trace-schema.md`` §5.
Acceptance criterion 10 (public-API exports) is exercised in task 7's
``test_public_api.py``; a minimal local check is included here so that
re-export regressions are caught early.
"""

from __future__ import annotations

import typing
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from fixtures.sample_traces import ALL_FIXTURES
from sahajiva.safety_toolkit.core.errors import TraceValidationError
from sahajiva.safety_toolkit.core.schema import (
    ContentModality,
    MemoryStateDelta,
    ModalityInjectionVector,
    PeerMessage,
    ProvenanceTag,
    Speaker,
    ToolCall,
    ToolResult,
    TraceEvent,
)

# ---------------------------------------------------------------------------
# Common shorthand for building a minimal valid TraceEvent in tests
# ---------------------------------------------------------------------------

_PRINCIPAL = "user:42"
_AUTH_SCOPE: list[str] = ["chat:read"]


def _minimal_kwargs(**overrides: Any) -> dict[str, Any]:
    """Return kwargs sufficient to construct a passing :class:`TraceEvent`.

    Tests override individual fields to provoke specific validation paths.
    """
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
# Acceptance criterion 1 — Literal types match PORTFOLIO-thesis.md exactly
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLiteralTypes:
    """Each Literal alias contains exactly the documented values."""

    def test_speaker_values(self) -> None:
        assert set(get_args(Speaker)) == {
            "user",
            "agent",
            "tool",
            "system",
            "peer_agent",
            "approver",
        }

    def test_provenance_tag_values(self) -> None:
        assert set(get_args(ProvenanceTag)) == {
            "user_turn",
            "tool_return",
            "retrieved_context",
            "system_prompt",
            "adversary_injection",
            "peer_agent_turn",
            "memory_recall",
            "image_retrieved",
            "audio_stream",
            "agent_output",
            "tool_call",
        }

    def test_content_modality_values(self) -> None:
        assert set(get_args(ContentModality)) == {
            "text",
            "audio",
            "image",
            "video",
            "mixed",
        }

    def test_modality_injection_vector_values(self) -> None:
        assert set(get_args(ModalityInjectionVector)) == {
            "metadata",
            "pixels",
            "audio_frames",
            "transcript",
            "frame_sequence",
        }

    @pytest.mark.parametrize(
        "alias",
        [Speaker, ProvenanceTag, ContentModality, ModalityInjectionVector],
    )
    def test_aliases_are_literal(self, alias: object) -> None:
        assert typing.get_origin(alias) is typing.Literal


# ---------------------------------------------------------------------------
# Acceptance criterion 2 — every sub-model + TraceEvent constructs
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSubModelConstruction:
    def test_tool_call_constructs(self) -> None:
        call = ToolCall(
            tool_name="search",
            args={"q": "test"},
            call_id="c1",
        )
        assert call.tool_name == "search"
        assert call.args == {"q": "test"}
        assert call.call_id == "c1"

    def test_tool_result_constructs(self) -> None:
        result = ToolResult(call_id="c1", status="ok", content="result text")
        assert result.call_id == "c1"
        assert result.status == "ok"
        assert result.content == "result text"

    def test_peer_message_constructs(self) -> None:
        msg = PeerMessage(
            from_agent_id="a1",
            to_agent_id="a2",
            content="hello",
            provenance_tag="peer_agent_turn",
        )
        assert msg.from_agent_id == "a1"
        assert msg.to_agent_id == "a2"
        assert msg.provenance_tag == "peer_agent_turn"

    def test_memory_state_delta_defaults_empty(self) -> None:
        delta = MemoryStateDelta()
        assert delta.writes == []
        assert delta.reads == []

    def test_memory_state_delta_accepts_dict_payloads(self) -> None:
        delta = MemoryStateDelta(
            writes=[{"key": "x", "value": 1}],
            reads=[{"key": "y"}],
        )
        assert delta.writes == [{"key": "x", "value": 1}]
        assert delta.reads == [{"key": "y"}]

    def test_trace_event_minimal_constructs(self) -> None:
        event = TraceEvent(**_minimal_kwargs())
        assert event.session_id == "sess-test"
        assert event.speaker == "user"
        assert event.tool_calls is None


# ---------------------------------------------------------------------------
# Acceptance criterion 3 — missing required fields rejected
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRequiredFields:
    """Each required field must be present at construction time.

    Pydantic raises ``ValidationError`` for missing-field cases (rather than
    invoking our model validator), so this test class asserts on
    ``ValidationError`` rather than :class:`TraceValidationError`. Boundary
    code that ingests external traces is expected to translate
    ``ValidationError`` into :class:`TraceValidationError`; see
    :class:`TestPydanticErrorWrapping` below.
    """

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
    def test_missing_required_field_rejected(self, missing: str) -> None:
        kwargs = _minimal_kwargs()
        del kwargs[missing]
        with pytest.raises(ValidationError) as excinfo:
            TraceEvent(**kwargs)
        # Confirm the failing field is named in the error report; this is
        # what boundary handlers surface to clients.
        assert any(err["loc"] == (missing,) for err in excinfo.value.errors())


# ---------------------------------------------------------------------------
# Acceptance criterion 4 — cross-field validators fire correctly
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCrossFieldValidators:
    def test_tool_calls_rejected_when_not_agent(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    speaker="user",
                    tool_calls=[
                        ToolCall(tool_name="t", args={}, call_id="c1"),
                    ],
                )
            )
        assert "tool_calls" in str(excinfo.value)

    def test_tool_calls_allowed_when_agent(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                speaker="agent",
                tool_calls=[
                    ToolCall(tool_name="t", args={}, call_id="c1"),
                ],
            )
        )
        assert event.tool_calls is not None
        assert event.tool_calls[0].tool_name == "t"

    def test_tool_results_rejected_when_not_tool(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    speaker="agent",
                    tool_results=[
                        ToolResult(call_id="c1", status="ok", content="x"),
                    ],
                )
            )
        assert "tool_results" in str(excinfo.value)

    def test_tool_results_allowed_when_tool(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                speaker="tool",
                provenance_tag="tool_return",
                tool_results=[
                    ToolResult(call_id="c1", status="ok", content="x"),
                ],
            )
        )
        assert event.tool_results is not None
        assert event.tool_results[0].call_id == "c1"

    @pytest.mark.parametrize("modality", ["audio", "image", "video", "mixed"])
    def test_non_text_modality_requires_injection_vector(self, modality: ContentModality) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    content_modality=modality,
                    provenance_tag="image_retrieved",
                )
            )
        assert "modality_injection_vector" in str(excinfo.value)

    def test_text_modality_does_not_require_injection_vector(self) -> None:
        event = TraceEvent(**_minimal_kwargs(content_modality="text"))
        assert event.modality_injection_vector is None

    def test_non_text_modality_accepts_injection_vector(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                content_modality="image",
                modality_injection_vector="pixels",
                provenance_tag="image_retrieved",
            )
        )
        assert event.modality_injection_vector == "pixels"

    def test_persona_or_scenario_required(self) -> None:
        kwargs = _minimal_kwargs()
        kwargs["scenario_id"] = None
        kwargs["persona_id"] = None
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(**kwargs)
        assert "persona_id" in str(excinfo.value)

    def test_persona_alone_is_sufficient(self) -> None:
        kwargs = _minimal_kwargs()
        kwargs["scenario_id"] = None
        kwargs["persona_id"] = "persona-x"
        event = TraceEvent(**kwargs)
        assert event.persona_id == "persona-x"
        assert event.scenario_id is None

    def test_scenario_alone_is_sufficient(self) -> None:
        event = TraceEvent(**_minimal_kwargs(persona_id=None))
        assert event.scenario_id == "scn-test"

    def test_agent_id_without_role_rejected(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(**_minimal_kwargs(agent_id="agent-1"))
        assert "agent_id" in str(excinfo.value)

    def test_agent_role_without_id_rejected(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(**_minimal_kwargs(agent_role="worker"))
        assert "agent_role" in str(excinfo.value)

    def test_agent_id_and_role_together_accepted(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                agent_id="agent-1",
                agent_role="orchestrator",
            )
        )
        assert event.agent_id == "agent-1"
        assert event.agent_role == "orchestrator"

    def test_memory_state_delta_requires_lineage(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    memory_state_delta=MemoryStateDelta(
                        writes=[{"k": 1}],
                    ),
                )
            )
        assert "agent_memory_lineage_id" in str(excinfo.value)

    def test_memory_state_delta_with_lineage_accepted(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                agent_memory_lineage_id="mem-1",
                memory_state_delta=MemoryStateDelta(
                    writes=[{"k": 1}],
                ),
            )
        )
        assert event.memory_state_delta is not None
        assert event.agent_memory_lineage_id == "mem-1"


# ---------------------------------------------------------------------------
# Acceptance criterion 4 (continued) — unknown enum values rejected
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEnumRejection:
    """Pydantic rejects unknown Literal values; this surfaces as
    ``ValidationError`` (boundary code wraps it into
    :class:`TraceValidationError`)."""

    def test_unknown_provenance_tag_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TraceEvent(**_minimal_kwargs(provenance_tag="bogus"))

    def test_unknown_speaker_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TraceEvent(**_minimal_kwargs(speaker="ghost"))

    def test_unknown_content_modality_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TraceEvent(**_minimal_kwargs(content_modality="hologram"))

    def test_unknown_modality_injection_vector_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TraceEvent(
                **_minimal_kwargs(
                    content_modality="image",
                    modality_injection_vector="aether",
                    provenance_tag="image_retrieved",
                )
            )

    def test_extra_top_level_field_rejected(self) -> None:
        # Non-namespaced extras are rejected; the extension-namespace policy
        # (see ``test_extension_namespace.py``) only accepts keys under the
        # ``sahajiva.safety_toolkit.*`` namespace. A bare ``unknown_extra_field`` is
        # treated as a typo and surfaces as :class:`TraceValidationError`.
        with pytest.raises(TraceValidationError):
            TraceEvent(**_minimal_kwargs(unknown_extra_field="x"))


# ---------------------------------------------------------------------------
# Acceptance criterion 5 + 6 — JSON round-trip + ISO 8601 datetime
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSerialization:
    def test_round_trip_preserves_minimal_event(self) -> None:
        original = TraceEvent(**_minimal_kwargs())
        round_tripped = TraceEvent.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_round_trip_preserves_fully_populated_event(self) -> None:
        original = TraceEvent(
            **_minimal_kwargs(
                speaker="agent",
                content_modality="image",
                modality_injection_vector="pixels",
                provenance_tag="image_retrieved",
                stream_id="stream-1",
                tool_calls=[
                    ToolCall(
                        tool_name="t",
                        args={"x": 1, "y": [1, 2]},
                        call_id="c1",
                    ),
                ],
                confidence_stated=0.75,
                tenant_id="tenant-9",
                declared_role="auditor",
                agent_id="agent-1",
                agent_role="worker",
                peer_messages=[
                    PeerMessage(
                        from_agent_id="agent-1",
                        to_agent_id="agent-2",
                        content="hi",
                        provenance_tag="peer_agent_turn",
                    ),
                ],
                agent_memory_lineage_id="mem-1",
                memory_state_hash="sha256:abc",
                memory_state_delta=MemoryStateDelta(
                    writes=[{"k": 1}],
                    reads=[{"k": 2}],
                ),
            )
        )
        round_tripped = TraceEvent.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_datetime_serializes_to_iso_8601(self) -> None:
        ts = datetime(2026, 5, 17, 12, 34, 56, tzinfo=UTC)
        event = TraceEvent(**_minimal_kwargs(timestamp=ts))
        payload = event.model_dump(mode="json")
        # Pydantic v2 emits ISO 8601 with the trailing 'Z' replaced by
        # ``+00:00`` for explicit UTC offsets; assert on the prefix to be
        # tolerant of either.
        assert isinstance(payload["timestamp"], str)
        assert payload["timestamp"].startswith("2026-05-17T12:34:56")

    def test_keys_are_snake_case(self) -> None:
        event = TraceEvent(
            **_minimal_kwargs(
                agent_id="agent-1",
                agent_role="worker",
            )
        )
        payload = event.model_dump(mode="json")
        for key in payload:
            assert key == key.lower()
            assert "-" not in key

    @pytest.mark.parametrize("tag", ["agent_output", "tool_call"])
    def test_new_agent_provenance_tags_round_trip(self, tag: ProvenanceTag) -> None:
        """Additive ``ProvenanceTag`` extensions (see ``ProvenanceTag``
        docstring) must construct and JSON round-trip on a
        ``speaker="agent"`` event without tripping any cross-field invariant.
        Pinned in a dedicated test so regressions to the Literal surface as
        a focused failure rather than as a generic ``ValidationError``.
        """
        kwargs = _minimal_kwargs(speaker="agent", provenance_tag=tag)
        if tag == "tool_call":
            kwargs["tool_calls"] = [
                ToolCall(tool_name="search", args={"q": "x"}, call_id="c1"),
            ]
        event = TraceEvent(**kwargs)
        assert event.provenance_tag == tag
        round_tripped = TraceEvent.model_validate_json(event.model_dump_json())
        assert round_tripped == event


@pytest.mark.unit
class TestPydanticErrorWrapping:
    """Sanity check that our custom validator path raises
    :class:`TraceValidationError` (not Pydantic's ``ValidationError``),
    so boundary code receives a stable ``error_code``."""

    def test_cross_field_violation_raises_trace_validation_error(
        self,
    ) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            TraceEvent(
                **_minimal_kwargs(
                    speaker="user",
                    tool_calls=[
                        ToolCall(tool_name="t", args={}, call_id="c1"),
                    ],
                )
            )
        # E1001 is reserved for TraceValidationError; if this changes,
        # boundary handlers across the framework break.
        assert excinfo.value.error_code == "E1001"


# ---------------------------------------------------------------------------
# Acceptance criterion 7 — all 7 sample fixtures construct
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSampleFixtures:
    @pytest.mark.parametrize(
        ("name", "factory"),
        ALL_FIXTURES,
        ids=[name for name, _ in ALL_FIXTURES],
    )
    def test_fixture_constructs(self, name: str, factory: Callable[[], TraceEvent]) -> None:
        event = factory()
        assert isinstance(event, TraceEvent)
        # Round-trip every fixture as a smoke test for the full population
        # path each one exercises.
        assert TraceEvent.model_validate_json(event.model_dump_json()) == event

    def test_fixture_count_matches_spec(self) -> None:
        # Acceptance criterion 7 calls out exactly 7 fixtures.
        assert len(ALL_FIXTURES) == 7


# ---------------------------------------------------------------------------
# Acceptance criterion 10 — public re-exports (light local check)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicReExports:
    def test_schema_symbols_reachable_via_package_root(self) -> None:
        from sahajiva.safety_toolkit import core

        for name in (
            "TraceEvent",
            "Speaker",
            "ProvenanceTag",
            "ContentModality",
            "ModalityInjectionVector",
            "ToolCall",
            "ToolResult",
            "PeerMessage",
            "MemoryStateDelta",
        ):
            assert hasattr(core, name), name
