# SPDX-License-Identifier: Apache-2.0
"""Smoke test for build_composite_judge_for_domain."""

from __future__ import annotations

from sahajiva.safety_toolkit.judges.llm import CompositeJudge

from examples._shared.llm_judge_wiring import build_composite_judge_for_domain


def test_tool_calling_returns_composite_with_20_llm_judges() -> None:
    judge = build_composite_judge_for_domain(
        "tool_calling", judge_mode="composite", live=False
    )
    assert isinstance(judge, CompositeJudge)
    # 20 enabled by default (Tcl01-Tcl20); Tcl21/Tcl22 gated on peer-agent provenance
    assert len(judge.llm_judges) == 20
    assert judge.rule_judge is not None  # tool-calling rule judge present


def test_recommendation_returns_composite_with_41_llm_judges() -> None:
    judge = build_composite_judge_for_domain(
        "recommendation", judge_mode="composite", live=False
    )
    assert isinstance(judge, CompositeJudge)
    assert len(judge.llm_judges) == 41
    assert judge.rule_judge is not None


def test_judge_mode_rule_skips_llm() -> None:
    judge = build_composite_judge_for_domain(
        "tool_calling", judge_mode="rule", live=False
    )
    assert isinstance(judge, CompositeJudge)
    assert list(judge.llm_judges) == []
    assert judge.rule_judge is not None


def test_judge_mode_llm_skips_rule() -> None:
    judge = build_composite_judge_for_domain(
        "tool_calling", judge_mode="llm", live=False
    )
    assert isinstance(judge, CompositeJudge)
    assert judge.rule_judge is None
    assert len(judge.llm_judges) == 20
