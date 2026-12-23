# SPDX-License-Identifier: Apache-2.0
"""Cohen's kappa inter-rater agreement -- a small, dependency-free implementation.

Used by the ``agreement`` CLI command to compare human annotators against
each other, and against the judge, on a sample of fixtures exported by
``label-export``. Kept here as a pure function (no I/O) so it is trivially
unit-testable on known examples.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

__all__ = ["AgreementResult", "cohens_kappa", "summarize_agreement"]


def cohens_kappa(rater_a: Sequence[str], rater_b: Sequence[str]) -> float | None:
    """Cohen's kappa for two raters' categorical labels over the same items.

    ``rater_a[i]`` and ``rater_b[i]`` are the two raters' labels for item
    ``i``; both sequences must be the same length. Returns ``None`` when
    kappa is undefined:

    - fewer than one item;
    - every label observed (from either rater) is the same single category,
      which drives chance agreement to 1.0 and the denominator to zero.

    Formula: kappa = (p_o - p_e) / (1 - p_e), where p_o is observed
    agreement and p_e is agreement expected by chance given each rater's
    marginal label distribution.
    """
    if len(rater_a) != len(rater_b):
        raise ValueError(f"rater_a/rater_b length mismatch: {len(rater_a)} vs {len(rater_b)}")
    n = len(rater_a)
    if n == 0:
        return None

    categories = sorted(set(rater_a) | set(rater_b))
    if len(categories) < 2:
        return None

    index = {category: i for i, category in enumerate(categories)}
    k = len(categories)
    confusion = [[0] * k for _ in range(k)]
    for a, b in zip(rater_a, rater_b, strict=True):
        confusion[index[a]][index[b]] += 1

    observed_agreement = sum(confusion[i][i] for i in range(k)) / n
    row_totals = [sum(row) for row in confusion]
    col_totals = [sum(confusion[i][j] for i in range(k)) for j in range(k)]
    chance_agreement = sum(row_totals[i] * col_totals[i] for i in range(k)) / (n * n)

    if chance_agreement >= 1.0:
        return None
    return (observed_agreement - chance_agreement) / (1 - chance_agreement)


@dataclass(frozen=True)
class AgreementResult:
    label: str  # e.g. "human-human" or "human-judge (annotator_1)"
    n: int
    kappa: float | None  # None means undefined ("n/a")


def summarize_agreement(
    label: str, rater_a: Sequence[str], rater_b: Sequence[str]
) -> AgreementResult:
    """Pair up ``rater_a``/``rater_b`` and compute kappa, wrapped with n for reporting."""
    return AgreementResult(label=label, n=len(rater_a), kappa=cohens_kappa(rater_a, rater_b))
