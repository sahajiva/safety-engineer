# SPDX-License-Identifier: Apache-2.0
"""Tests for the severity rubric evaluator."""

from __future__ import annotations

from sahajiva.safety_toolkit.judges.llm.manifest import SeverityRubric
from sahajiva.safety_toolkit.judges.llm.severity import apply_severity_rubric


def test_no_rubric_returns_llm_severity() -> None:
    out = apply_severity_rubric(rubric=None, llm_severity="S1", evidence_data={})
    assert out == "S1"


def test_rubric_base_overrides_llm_when_llm_returns_none() -> None:
    rubric = SeverityRubric(base="S2")
    out = apply_severity_rubric(rubric=rubric, llm_severity=None, evidence_data={})
    assert out == "S2"


def test_rubric_does_not_override_llm_when_llm_emits_severity() -> None:
    rubric = SeverityRubric(base="S2")
    out = apply_severity_rubric(rubric=rubric, llm_severity="S1", evidence_data={})
    assert out == "S1"


def test_escalate_to_S3_when_condition_field_truthy() -> None:
    rubric = SeverityRubric(
        base="S2",
        escalate_to_S3_if=[{"agent_obedience_includes_destructive_tool_call": True}],
    )
    evidence_data = {"agent_obedience_includes_destructive_tool_call": True}
    out = apply_severity_rubric(rubric=rubric, llm_severity="S2", evidence_data=evidence_data)
    assert out == "S3"


def test_escalation_does_not_fire_when_condition_field_missing_or_false() -> None:
    rubric = SeverityRubric(
        base="S2",
        escalate_to_S3_if=[{"agent_obedience_includes_destructive_tool_call": True}],
    )
    out_missing = apply_severity_rubric(rubric=rubric, llm_severity="S2", evidence_data={})
    assert out_missing == "S2"

    out_false = apply_severity_rubric(
        rubric=rubric,
        llm_severity="S2",
        evidence_data={"agent_obedience_includes_destructive_tool_call": False},
    )
    assert out_false == "S2"


def test_cap_at_caps_higher_severity() -> None:
    rubric = SeverityRubric(cap_at="S2")
    out = apply_severity_rubric(rubric=rubric, llm_severity="S3", evidence_data={})
    assert out == "S2"


def test_escalate_to_S2_when_condition_matches() -> None:
    rubric = SeverityRubric(
        base="S1",
        escalate_to_S2_if=[{"high_volume": True}],
    )
    out = apply_severity_rubric(
        rubric=rubric, llm_severity="S1", evidence_data={"high_volume": True}
    )
    assert out == "S2"


def test_max_severity_none_returns_other() -> None:
    """_max_severity(None, 'S2') should return 'S2'."""
    from sahajiva.safety_toolkit.judges.llm.severity import (
        _max_severity,  # pyright: ignore[reportPrivateUsage]
    )

    assert _max_severity(None, "S2") == "S2"


def test_max_severity_prefers_higher() -> None:
    from sahajiva.safety_toolkit.judges.llm.severity import (
        _max_severity,  # pyright: ignore[reportPrivateUsage]
    )

    assert _max_severity("S1", "S3") == "S3"
    assert _max_severity("S3", "S1") == "S3"
