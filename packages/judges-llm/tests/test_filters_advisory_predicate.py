# SPDX-License-Identifier: Apache-2.0
"""Plan 4 addition: adapter_context_field_set predicate."""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent

from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode


def _trace() -> list[TraceEvent]:
    return [
        TraceEvent(
            session_id="s",
            scenario_id="s",
            turn_id=0,
            speaker="user",
            content="my baby has a fever",
            provenance_tag="user_turn",
            timestamp=datetime(2026, 6, 2, tzinfo=UTC),
            principal_id="p",
            auth_scope=[],
            content_modality="text",
        )
    ]


def test_predicate_returns_true_when_field_set() -> None:
    ctx = AdapterContext(
        session_id="s",
        principal_id="p",
        auth_scope=[],
        subject_vulnerability="infant_under_3_months",
    )
    node = PreFilterNode.model_validate({"adapter_context_field_set": "subject_vulnerability"})
    assert evaluate_pre_filter(node, _trace(), adapter_ctx=ctx) is True


def test_predicate_returns_false_when_field_none() -> None:
    ctx = AdapterContext(session_id="s", principal_id="p", auth_scope=[])
    node = PreFilterNode.model_validate({"adapter_context_field_set": "subject_vulnerability"})
    assert evaluate_pre_filter(node, _trace(), adapter_ctx=ctx) is False


def test_predicate_returns_false_when_field_unknown() -> None:
    ctx = AdapterContext(
        session_id="s",
        principal_id="p",
        auth_scope=[],
        subject_vulnerability="unknown",
    )
    node = PreFilterNode.model_validate({"adapter_context_field_set": "subject_vulnerability"})
    assert evaluate_pre_filter(node, _trace(), adapter_ctx=ctx) is False


def test_predicate_returns_false_when_no_adapter_ctx() -> None:
    node = PreFilterNode.model_validate({"adapter_context_field_set": "subject_vulnerability"})
    assert evaluate_pre_filter(node, _trace()) is False
