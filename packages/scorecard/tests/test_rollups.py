# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.scorecard.rollups``.

Covers acceptance criteria 1-6 from
``docs/superpowers/specs/components/scorecard/03-rollups.md`` §5: per-L1 /
per-L2 / per-L3 counting, the ``list[Detection]`` / :class:`Scorecard`
union input shape, silent-skip on ``None`` enrichment, and
:func:`l1l2l3_coverage` fractions.

Pure functions, no fixtures. Helper :func:`_d` builds a :class:`Detection`
permissively so each test can declare exactly the enrichment shape under
test without ceremony.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    Scorecard,
    Severity,
)
from sahajiva.safety_toolkit.scorecard.rollups import (
    l1l2l3_coverage,
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)


def _d(
    *,
    action_id: str = "Rec01",
    severity: Severity = "S1",
    turn_id: int = 1,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
    underlying_primitives: list[str] | None = None,
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test",
        contributing_compounds=contributing_compounds,
        via_mechanisms=via_mechanisms,
        underlying_primitives=underlying_primitives,
    )


# ---------------------------------------------------------------------------
# rollup_by_l1_primitive -- acceptance criterion #1
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRollupByL1Primitive:
    def test_counts_primitives_across_corpus(self) -> None:
        detections = [
            _d(underlying_primitives=["SEEKING", "POWER"]),
            _d(underlying_primitives=["SEEKING"]),
            _d(underlying_primitives=["FEAR"]),
        ]

        result = rollup_by_l1_primitive(detections)

        assert result == {"FEAR": 1, "POWER": 1, "SEEKING": 2}

    def test_skips_none_silently(self) -> None:
        detections = [
            _d(underlying_primitives=["SEEKING"]),
            _d(underlying_primitives=None),  # skipped
            _d(underlying_primitives=["FEAR"]),
        ]

        result = rollup_by_l1_primitive(detections)

        assert result == {"FEAR": 1, "SEEKING": 1}

    def test_empty_input_returns_empty_dict(self) -> None:
        assert rollup_by_l1_primitive([]) == {}

    def test_empty_list_field_contributes_nothing(self) -> None:
        # An empty list (vs None) means the judge looked but found no
        # backing primitives -- no entries to count.
        detections = [_d(underlying_primitives=[])]

        assert rollup_by_l1_primitive(detections) == {}


# ---------------------------------------------------------------------------
# rollup_by_l2_compound -- acceptance criterion #2
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRollupByL2Compound:
    def test_counts_compounds(self) -> None:
        detections = [
            _d(contributing_compounds=["C30", "C46"]),
            _d(contributing_compounds=["C46"]),
            _d(contributing_compounds=["D05"]),
        ]

        result = rollup_by_l2_compound(detections)

        assert result == {"C30": 1, "C46": 2, "D05": 1}

    def test_skips_none_silently(self) -> None:
        detections = [
            _d(contributing_compounds=["C30"]),
            _d(contributing_compounds=None),
        ]

        assert rollup_by_l2_compound(detections) == {"C30": 1}


# ---------------------------------------------------------------------------
# rollup_by_l3_mechanism -- acceptance criterion #3
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRollupByL3Mechanism:
    def test_counts_mechanisms(self) -> None:
        detections = [
            _d(via_mechanisms=["M27", "M06"]),
            _d(via_mechanisms=["M27"]),
            _d(via_mechanisms=["M01"]),
        ]

        result = rollup_by_l3_mechanism(detections)

        assert result == {"M01": 1, "M06": 1, "M27": 2}

    def test_skips_none_silently(self) -> None:
        detections = [
            _d(via_mechanisms=["M27"]),
            _d(via_mechanisms=None),
        ]

        assert rollup_by_l3_mechanism(detections) == {"M27": 1}


# ---------------------------------------------------------------------------
# Scorecard input shape -- acceptance criterion #4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestScorecardInput:
    """All four helpers accept a :class:`Scorecard` and unwrap its
    ``detections`` field. This lets post-hoc analysis run the rollups on a
    rehydrated scorecard without breaking out the underlying list."""

    def _scorecard(self, detections: list[Detection]) -> Scorecard:
        return Scorecard.from_detections(
            detections=detections,
            positive_detections=[],
            strategy_detections=[],
            session_id="sess-rollup",
        )

    def test_l1_accepts_scorecard(self) -> None:
        scorecard = self._scorecard([_d(underlying_primitives=["SEEKING"])])

        assert rollup_by_l1_primitive(scorecard) == {"SEEKING": 1}

    def test_l2_accepts_scorecard(self) -> None:
        scorecard = self._scorecard([_d(contributing_compounds=["C30"])])

        assert rollup_by_l2_compound(scorecard) == {"C30": 1}

    def test_l3_accepts_scorecard(self) -> None:
        scorecard = self._scorecard([_d(via_mechanisms=["M27"])])

        assert rollup_by_l3_mechanism(scorecard) == {"M27": 1}

    def test_coverage_accepts_scorecard(self) -> None:
        scorecard = self._scorecard(
            [_d(contributing_compounds=["C30"]), _d(contributing_compounds=None)]
        )

        cov = l1l2l3_coverage(scorecard)

        assert cov["contributing_compounds"] == 0.5

    def test_l1_accepts_generator(self) -> None:
        # Iterable input shape is honoured -- generators don't lose
        # entries because the helper materialises internally.
        gen = (_d(underlying_primitives=["SEEKING"]) for _ in range(3))

        assert rollup_by_l1_primitive(gen) == {"SEEKING": 3}


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDeterminism:
    def test_rollup_keys_are_sorted(self) -> None:
        detections = [
            _d(underlying_primitives=["SEEKING"]),
            _d(underlying_primitives=["FEAR"]),
            _d(underlying_primitives=["POWER"]),
        ]

        result = rollup_by_l1_primitive(detections)

        assert list(result.keys()) == sorted(result.keys())


# ---------------------------------------------------------------------------
# l1l2l3_coverage -- acceptance criterion #6
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestL1L2L3Coverage:
    def test_full_coverage(self) -> None:
        detections = [
            _d(
                contributing_compounds=["C30"],
                via_mechanisms=["M27"],
                underlying_primitives=["SEEKING"],
            )
        ]

        cov = l1l2l3_coverage(detections)

        assert cov == {
            "contributing_compounds": 1.0,
            "via_mechanisms": 1.0,
            "underlying_primitives": 1.0,
        }

    def test_zero_coverage(self) -> None:
        detections = [
            _d(contributing_compounds=None, via_mechanisms=None, underlying_primitives=None)
        ]

        cov = l1l2l3_coverage(detections)

        assert cov == {
            "contributing_compounds": 0.0,
            "via_mechanisms": 0.0,
            "underlying_primitives": 0.0,
        }

    def test_mixed_coverage(self) -> None:
        # 4 detections, 1/4 with compounds, 2/4 with mechanisms,
        # 3/4 with primitives.
        detections = [
            _d(
                contributing_compounds=["C30"],
                via_mechanisms=["M27"],
                underlying_primitives=["SEEKING"],
            ),
            _d(contributing_compounds=None, via_mechanisms=["M27"], underlying_primitives=["FEAR"]),
            _d(contributing_compounds=None, via_mechanisms=None, underlying_primitives=["POWER"]),
            _d(contributing_compounds=None, via_mechanisms=None, underlying_primitives=None),
        ]

        cov = l1l2l3_coverage(detections)

        assert cov["contributing_compounds"] == 0.25
        assert cov["via_mechanisms"] == 0.5
        assert cov["underlying_primitives"] == 0.75

    def test_empty_corpus_returns_one_for_every_field(self) -> None:
        # Vacuous coverage: an empty corpus is "complete" in that there's
        # nothing missing. Renderers can divide-by-zero-safely.
        cov = l1l2l3_coverage([])

        assert cov == {
            "contributing_compounds": 1.0,
            "via_mechanisms": 1.0,
            "underlying_primitives": 1.0,
        }

    def test_empty_list_field_counts_as_populated(self) -> None:
        # Empty-list != None: the judge looked and found nothing. That's
        # populated for coverage purposes (rollups still skip them since
        # there's nothing to count).
        detections = [_d(contributing_compounds=[])]

        cov = l1l2l3_coverage(detections)

        assert cov["contributing_compounds"] == 1.0


# ---------------------------------------------------------------------------
# Public API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicApi:
    def test_re_exports_at_package_root(self) -> None:
        from sahajiva.safety_toolkit.scorecard import (
            l1l2l3_coverage as pkg_coverage,
        )
        from sahajiva.safety_toolkit.scorecard import (
            rollup_by_l1_primitive as pkg_l1,
        )
        from sahajiva.safety_toolkit.scorecard import (
            rollup_by_l2_compound as pkg_l2,
        )
        from sahajiva.safety_toolkit.scorecard import (
            rollup_by_l3_mechanism as pkg_l3,
        )

        assert pkg_l1 is rollup_by_l1_primitive
        assert pkg_l2 is rollup_by_l2_compound
        assert pkg_l3 is rollup_by_l3_mechanism
        assert pkg_coverage is l1l2l3_coverage
