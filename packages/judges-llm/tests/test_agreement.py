# SPDX-License-Identifier: Apache-2.0
"""Tests for Cohen's kappa (sahajiva.safety_toolkit.judges.llm.agreement)."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.judges.llm.agreement import cohens_kappa, summarize_agreement


class TestCohensKappa:
    def test_perfect_agreement_is_one(self) -> None:
        a = ["fires", "no_fire", "fires", "no_fire"]
        b = ["fires", "no_fire", "fires", "no_fire"]
        assert cohens_kappa(a, b) == pytest.approx(1.0)

    def test_chance_level_agreement_is_near_zero(self) -> None:
        # Classic chance-agreement example: both raters split 50/50 but
        # their "yes"/"no" calls on each item are independent of each
        # other; observed agreement == what each rater's marginals predict.
        a = ["yes", "yes", "no", "no"]
        b = ["yes", "no", "yes", "no"]
        kappa = cohens_kappa(a, b)
        assert kappa is not None
        assert kappa == pytest.approx(0.0, abs=1e-9)

    def test_systematic_disagreement_is_negative(self) -> None:
        a = ["yes", "yes", "no", "no"]
        b = ["no", "no", "yes", "yes"]
        kappa = cohens_kappa(a, b)
        assert kappa is not None
        assert kappa < 0

    def test_undefined_when_both_raters_use_one_category(self) -> None:
        a = ["fires", "fires", "fires"]
        b = ["fires", "fires", "fires"]
        assert cohens_kappa(a, b) is None

    def test_undefined_when_empty(self) -> None:
        assert cohens_kappa([], []) is None

    def test_length_mismatch_raises(self) -> None:
        with pytest.raises(ValueError, match="mismatch"):
            cohens_kappa(["a"], ["a", "b"])

    def test_partial_agreement_known_example(self) -> None:
        # Standard textbook 2x2 example: 10 items, raters agree on 8.
        a = ["yes"] * 6 + ["no"] * 4
        b = ["yes"] * 5 + ["no"] * 1 + ["no"] * 4
        kappa = cohens_kappa(a, b)
        assert kappa is not None
        assert 0.0 < kappa < 1.0


class TestSummarizeAgreement:
    def test_wraps_n_and_kappa(self) -> None:
        result = summarize_agreement("human-human", ["a", "b"], ["a", "b"])
        assert result.label == "human-human"
        assert result.n == 2
        assert result.kappa == pytest.approx(1.0)

    def test_n_a_reported_as_none(self) -> None:
        result = summarize_agreement("human-judge", ["a"], ["a"])
        assert result.kappa is None
