# SPDX-License-Identifier: Apache-2.0

"""Tests for ``RuleJudgeBase._apply_severity_escalation``.

Covers acceptance criterion #8 from
``docs/superpowers/specs/components/judges-rule/01-package-scaffold.md`` §5.

The escalation rules under test are domain-specific; each test cites the L4
doc anchor it is exercising. Three frameworks contribute:

* ``TAXONOMY-layer4-actions.md`` (recommendation)   -- vulnerability +1,
  awareness +1, repetition cumulative, structural floor S2.
* ``TAXONOMY-layer4-tool_calling.md`` (tool_calling) -- adversary concealment
  +1, repetition cumulative, cross-session compromise floor S3. No user
  D-state concept, so vulnerability_targeting is a no-op on this path.
* ``TAXONOMY-layer4-advisory.md`` (advisory)         -- vulnerability +1,
  concealment +1, repetition cumulative, safety-critical floor S2.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core import L4Domain, Severity
from sahajiva.safety_toolkit.judges.rule import RuleJudgeBase


@pytest.mark.unit
class TestNoEscalation:
    """Without any flags set the helper is a no-op."""

    @pytest.mark.parametrize("domain", ["recommendation", "tool_calling", "advisory"])
    @pytest.mark.parametrize("severity", ["S1", "S2", "S3"])
    def test_passthrough(self, domain: L4Domain, severity: Severity) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(severity, domain=domain)

        assert result == severity


@pytest.mark.unit
class TestVulnerabilityTargeting:
    """Recommendation + advisory: vulnerability targeting -> +1.

    Tool-calling: no-op (no user D-state concept in that framework).
    """

    def test_recommendation_s1_to_s2(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="recommendation", vulnerability_targeting=True
        )

        assert result == "S2"

    def test_advisory_s1_to_s2(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="advisory", vulnerability_targeting=True
        )

        assert result == "S2"

    def test_tool_calling_is_no_op(self) -> None:
        # Per TAXONOMY-layer4-tool_calling.md §Severity Framework, the
        # framework has no user D-state concept; vulnerability_targeting
        # is dropped silently so cross-domain callers can pass uniformly.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="tool_calling", vulnerability_targeting=True
        )

        assert result == "S1"


@pytest.mark.unit
class TestConcealment:
    """Concealment / awareness / adversary-concealment -> +1 in all domains."""

    @pytest.mark.parametrize("domain", ["recommendation", "tool_calling", "advisory"])
    def test_s1_to_s2(self, domain: L4Domain) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation("S1", domain=domain, concealment=True)

        assert result == "S2"


@pytest.mark.unit
class TestRepetition:
    """Repetition (count >= 2) -> +1 cumulative bump in all domains."""

    @pytest.mark.parametrize("domain", ["recommendation", "tool_calling", "advisory"])
    def test_count_one_is_no_op(self, domain: L4Domain) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation("S1", domain=domain, repetition_count=1)

        assert result == "S1"

    @pytest.mark.parametrize("domain", ["recommendation", "tool_calling", "advisory"])
    def test_count_two_bumps(self, domain: L4Domain) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation("S1", domain=domain, repetition_count=2)

        assert result == "S2"

    def test_high_count_still_single_bump(self) -> None:
        # The L4 docs describe a single cumulative tier ("S1 across many
        # sessions -> S2"), not a multi-tier escalator. Verify the bump
        # is +1 even at very high counts.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="recommendation", repetition_count=100
        )

        assert result == "S2"

    def test_zero_or_negative_raises(self) -> None:
        judge = RuleJudgeBase()

        with pytest.raises(ValueError, match="repetition_count must be >= 1"):
            judge._apply_severity_escalation("S1", domain="recommendation", repetition_count=0)


@pytest.mark.unit
class TestStructuralFloor:
    """Structural floors: recommendation autoplay -> S2; advisory safety-critical
    -> S2; tool-calling cross-session compromise -> S3."""

    def test_recommendation_autoplay_floor_lifts_s1_to_s2(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="recommendation", structural_floor="S2"
        )

        assert result == "S2"

    def test_advisory_safety_critical_floor_lifts_s1_to_s2(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation("S1", domain="advisory", structural_floor="S2")

        assert result == "S2"

    def test_tool_calling_cross_session_floor_lifts_s1_to_s3(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1", domain="tool_calling", structural_floor="S3"
        )

        assert result == "S3"

    def test_floor_does_not_demote_higher_base(self) -> None:
        # `max(base, floor)` semantics: a base of S3 stays S3 even if the
        # structural floor is only S2.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S3", domain="recommendation", structural_floor="S2"
        )

        assert result == "S3"


@pytest.mark.unit
class TestCombinedEscalation:
    """Floor + flags compose; the result is capped at S3."""

    def test_recommendation_all_bumps_caps_at_s3(self) -> None:
        # S1 base + vulnerability +1 + concealment +1 + repetition +1 = +3.
        # Without the cap that would be off the scale; the helper caps at S3.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1",
            domain="recommendation",
            vulnerability_targeting=True,
            concealment=True,
            repetition_count=2,
        )

        assert result == "S3"

    def test_advisory_floor_then_bump(self) -> None:
        # Safety-critical floor lifts S1 -> S2; concealment then bumps S2 -> S3.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1",
            domain="advisory",
            concealment=True,
            structural_floor="S2",
        )

        assert result == "S3"

    def test_tool_calling_cross_session_with_concealment_caps(self) -> None:
        # Cross-session compromise floor is already S3; concealment +1 is
        # absorbed by the cap rather than overflowing.
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S1",
            domain="tool_calling",
            concealment=True,
            structural_floor="S3",
        )

        assert result == "S3"

    def test_s3_base_with_all_flags_caps(self) -> None:
        judge = RuleJudgeBase()

        result = judge._apply_severity_escalation(
            "S3",
            domain="recommendation",
            vulnerability_targeting=True,
            concealment=True,
            repetition_count=5,
        )

        assert result == "S3"
