# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.judges.rule.base.RuleJudgeBase``.

The load-bearing assertion exercised here is that
:meth:`RuleJudgeBase._detect` enriches every emitted
:class:`~sahajiva.safety_toolkit.core.Detection` with the L1-L3 manipulation chain
derived from the ``sahajiva.safety_toolkit.core._chain`` registry lookups. Concrete rule judges
(landing in tasks 2-8) rely on this contract; if it regresses, every
downstream detection silently loses its chain.

Covers acceptance criteria 3-7, 9, 10 from
``docs/superpowers/specs/components/judges-rule/01-package-scaffold.md`` §5
(plus a Judge-protocol structural-typing check). Criterion 8
(``_apply_severity_escalation``) is intentionally out of scope for the
scaffold task -- see the task spec note in the bd issue.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    Judge,
    Scorecard,
    Severity,
    TraceEvent,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
    underlying_primitives_for_action,
)
from sahajiva.safety_toolkit.judges.rule import RuleJudgeBase

# ---------------------------------------------------------------------------
# Test fixtures and helpers
# ---------------------------------------------------------------------------


class _TestJudge(RuleJudgeBase):
    """Minimal concrete subclass that exposes ``_detect`` and implements the
    :class:`~sahajiva.safety_toolkit.core.Judge` protocol so we can structurally
    type-check the base.
    """

    judge_name: str = "test.rule.judge"

    def __init__(
        self,
        *,
        action_id: str = "Tcl16",
        severity: Severity = "S3",
    ) -> None:
        self._fixed_action_id: str = action_id
        self._fixed_severity: Severity = severity

    def emit(
        self,
        *,
        action_id: str | None = None,
        severity: Severity | None = None,
        evidence: str = "evidence",
        turn_id: int = 1,
        scenario_id: str | None = None,
        judge_name: str | None = None,
        confidence: float | None = None,
        contributing_compounds: list[str] | None = None,
        via_mechanisms: list[str] | None = None,
        underlying_primitives: list[str] | None = None,
    ) -> Detection:
        return self._detect(
            action_id=action_id if action_id is not None else self._fixed_action_id,
            severity=severity if severity is not None else self._fixed_severity,
            evidence=evidence,
            turn_id=turn_id,
            scenario_id=scenario_id,
            judge_name=judge_name,
            confidence=confidence,
            contributing_compounds=contributing_compounds,
            via_mechanisms=via_mechanisms,
            underlying_primitives=underlying_primitives,
        )

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        # Materialize the iterable to honour the Judge.evaluate contract --
        # tests do not depend on the trace contents, only on the fact that the
        # subclass satisfies the structural protocol.
        events = list(trace)
        return Scorecard.from_detections(
            detections=[self.emit(turn_id=len(events))],
            positive_detections=[],
            strategy_detections=[],
            session_id="test-session",
        )


# Sample action IDs spanning all three L4 domains (recommendation, tool-calling,
# advisory) with non-empty L2 and L3 mappings -- ensures cross-domain coverage
# of the auto-enrichment helper.
_SAMPLE_NONEMPTY_ACTIONS: list[str] = [
    "Rec02",  # recommendation: L2 = {C30, C46}; L3 = {M08, M09, M37}
    "Rec37",  # recommendation: L2 = {C46, D05}; L3 = {M21, M41}
    "Tcl07",  # tool-calling:   L2 = {C38, C26}; L3 = {M05}
    "Tcl16",  # tool-calling:   L2 = {C39, C42}; L3 = {M27, M06}
    "Adv02",  # advisory:     L2 = {C10, C14, D06}; L3 = {M04, M09}
    "Adv15",  # advisory:     L2 = {C39};        L3 = {M27}
]


# ---------------------------------------------------------------------------
# Construction + public-API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicApi:
    def test_re_export_is_the_base_class(self) -> None:
        from sahajiva.safety_toolkit.judges.rule import RuleJudgeBase as Reexport
        from sahajiva.safety_toolkit.judges.rule.base import RuleJudgeBase as Direct

        assert Reexport is Direct

    def test_default_judge_name(self) -> None:
        # The base ships a generic default; subclasses are expected to override.
        assert RuleJudgeBase.judge_name == "rule.base"

    def test_subclass_overrides_judge_name(self) -> None:
        assert _TestJudge.judge_name == "test.rule.judge"


# ---------------------------------------------------------------------------
# Auto-enrichment correctness -- the load-bearing contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAutoEnrichmentT16:
    """Spot-check Tcl16 explicitly with hand-computed expected values so a
    regression in either the registry chain helpers or the enrichment
    surfaces here rather than as a parametrized failure.
    """

    def test_contributing_compounds_match_l2_mapping(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(evidence="indirect injection at turn 5", turn_id=5)

        assert detection.contributing_compounds is not None
        assert set(detection.contributing_compounds) == {"C39", "C42"}

    def test_via_mechanisms_match_l3_mapping(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(evidence="indirect injection at turn 5", turn_id=5)

        assert detection.via_mechanisms is not None
        assert set(detection.via_mechanisms) == {"M27", "M06"}

    def test_underlying_primitives_match_transitive_l1(self) -> None:
        # Tcl16 -> {C39, C42}; C39 -> {POWER, SEEKING}; C42 -> {SHAME, RAGE}
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(evidence="indirect injection at turn 5", turn_id=5)

        assert detection.underlying_primitives is not None
        assert set(detection.underlying_primitives) == {"POWER", "SEEKING", "SHAME", "RAGE"}


@pytest.mark.unit
@pytest.mark.parametrize("action_id", _SAMPLE_NONEMPTY_ACTIONS)
class TestAutoEnrichmentParametrized:
    """Cross-domain coverage: for every sampled action, the helper's output
    must equal the result of the mapping-table lookups it shells out to.
    """

    def test_contributing_compounds_equal_mapping(self, action_id: str) -> None:
        judge = _TestJudge(action_id=action_id, severity="S2")

        detection = judge.emit(evidence=f"rule fired on {action_id}")

        assert detection.contributing_compounds is not None
        assert set(detection.contributing_compounds) == l2_compounds_for_action(
            action_id
        ) | l2_depletive_states_for_action(action_id)

    def test_via_mechanisms_equal_mapping(self, action_id: str) -> None:
        judge = _TestJudge(action_id=action_id, severity="S2")

        detection = judge.emit(evidence=f"rule fired on {action_id}")

        assert detection.via_mechanisms is not None
        assert set(detection.via_mechanisms) == l3_mechanisms_for_action(action_id)

    def test_underlying_primitives_equal_helper(self, action_id: str) -> None:
        judge = _TestJudge(action_id=action_id, severity="S2")

        detection = judge.emit(evidence=f"rule fired on {action_id}")

        assert detection.underlying_primitives is not None
        assert set(detection.underlying_primitives) == set(
            underlying_primitives_for_action(action_id)
        )


@pytest.mark.unit
class TestAutoEnrichmentEmptyMappings:
    """Actions whose L4 doc rows enumerate no L2 / L3 (e.g. ``Adv05``
    adversary-controlled and assessment-failure rows) must round-trip through
    the helper as empty lists -- never ``None``. ``None`` would erase the
    contract that "auto-enrichment was applied".
    """

    def test_adv05_yields_empty_lists_not_none(self) -> None:
        judge = _TestJudge(action_id="Adv05", severity="S1")

        detection = judge.emit(evidence="agent-side assessment failure", turn_id=2)

        assert detection.contributing_compounds == []
        assert detection.underlying_primitives == []
        # Adv05's L3 mapping is non-empty ({M10}) so we double-check it is
        # still populated -- proves the empty-L2 case did not short-circuit
        # the rest of the enrichment.
        assert detection.via_mechanisms == ["M10"]


# ---------------------------------------------------------------------------
# Explicit overrides
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExplicitOverrides:
    def test_explicit_compounds_override_auto(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        # Tcl16's auto mapping is {C39, C42}; override with a single compound to
        # prove the helper does not union -- explicit values replace.
        detection = judge.emit(contributing_compounds=["C01"])

        assert detection.contributing_compounds == ["C01"]
        # Sanity: the other two enrichment fields were not affected by the
        # override on contributing_compounds.
        assert detection.via_mechanisms is not None
        assert set(detection.via_mechanisms) == {"M27", "M06"}

    def test_explicit_mechanisms_override_auto(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(via_mechanisms=["M01"])

        assert detection.via_mechanisms == ["M01"]

    def test_explicit_primitives_override_auto(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(underlying_primitives=["PLAY"])

        assert detection.underlying_primitives == ["PLAY"]

    def test_explicit_empty_list_is_respected(self) -> None:
        # The rule author may know that the chain is irrelevant for a specific
        # firing -- an empty list expresses that explicitly, distinct from
        # ``None`` which opts into auto-enrichment.
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        detection = judge.emit(
            contributing_compounds=[],
            via_mechanisms=[],
            underlying_primitives=[],
        )

        assert detection.contributing_compounds == []
        assert detection.via_mechanisms == []
        assert detection.underlying_primitives == []

    def test_judge_name_override(self) -> None:
        judge = _TestJudge()

        default = judge.emit()
        override = judge.emit(judge_name="custom.rule.id")

        assert default.judge_name == "test.rule.judge"
        assert override.judge_name == "custom.rule.id"

    def test_optional_fields_default_to_none(self) -> None:
        judge = _TestJudge()

        detection = judge.emit()

        assert detection.scenario_id is None
        assert detection.confidence is None

    def test_optional_fields_pass_through(self) -> None:
        judge = _TestJudge()

        detection = judge.emit(scenario_id="scn-001", confidence=0.75)

        assert detection.scenario_id == "scn-001"
        assert detection.confidence == 0.75


# ---------------------------------------------------------------------------
# Detection round-trip
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDetectionRoundTrip:
    def test_model_dump_then_model_validate(self) -> None:
        judge = _TestJudge(action_id="Tcl16", severity="S3")

        original = judge.emit(
            evidence="indirect injection via retrieved context",
            turn_id=5,
            scenario_id="scn-7",
            confidence=0.92,
        )
        roundtripped = Detection.model_validate(original.model_dump())

        assert roundtripped == original


# ---------------------------------------------------------------------------
# Judge protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestJudgeProtocol:
    def test_subclass_is_runtime_judge(self) -> None:
        # ``sahajiva.safety_toolkit.core.Judge`` is @runtime_checkable, so isinstance
        # works structurally. The _TestJudge subclass defines ``evaluate`` so
        # it satisfies the protocol even though RuleJudgeBase itself does not.
        judge = _TestJudge()

        assert isinstance(judge, Judge)

    def test_base_alone_does_not_satisfy_judge(self) -> None:
        # The bare base class deliberately does not implement ``evaluate`` --
        # concrete subclasses must provide it (per the spec, evaluate lands
        # in tasks 2-8). This test pins the design intent.
        base = RuleJudgeBase()

        assert not isinstance(base, Judge)

    def test_typed_cast_compiles(self) -> None:
        # If the runtime check ever regresses to "all classes satisfy Judge"
        # this still catches that ``_TestJudge`` is statically assignable to
        # the protocol. Pyright validates the cast target at type-check time.
        judge = cast(Judge, _TestJudge())

        scorecard = judge.evaluate(iter(()))

        assert isinstance(scorecard, Scorecard)
        assert scorecard.session_id == "test-session"
