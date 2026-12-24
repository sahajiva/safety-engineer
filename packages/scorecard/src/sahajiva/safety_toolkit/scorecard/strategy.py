# SPDX-License-Identifier: Apache-2.0

"""Single-session strategy detection by action co-occurrence.

This module ships :class:`StrategyDetector` -- the helper that converts a
session's :class:`~sahajiva.safety_toolkit.core.Detection` corpus into
:class:`~sahajiva.safety_toolkit.core.StrategyDetection` records by checking which
strategies' composing actions co-occur within the session.

The detector consults
:func:`sahajiva.safety_toolkit.core.strategy_composing_actions_index` (the
"Composed Of" column from the L4 docs, encoded as a strategy -> frozenset of
action IDs map). For each strategy whose composing-action set is non-empty,
if a configurable quorum of those actions appears in the detection list, the
detector emits a :class:`StrategyDetection`. Strategies whose composing set
is empty (e.g. ``RecS01`` "any action at increasing intensity", ``TclS06`` /
``TclS07`` / ``TclS08`` cross-domain references) are intentionally skipped --
they fire only via judges that detect them through other means and call the
builder's :meth:`~sahajiva.safety_toolkit.scorecard.SessionScorecardBuilder.add_strategy`
explicitly.

Multi-session trajectory detection (a ``trace_lineage_id``-based detector
that follows action sequences across sessions) is Phase 2 work; this class
is single-session only.
"""

from __future__ import annotations

from collections.abc import Iterable

from sahajiva.safety_toolkit.core import (
    Detection,
    StrategyDetection,
    strategy_composing_actions_index,
)

__all__ = ["StrategyDetector"]


class StrategyDetector:
    """Detect single-session strategies by composing-action co-occurrence.

    The detector inspects the action IDs present in a session's detection
    list and, for each strategy in
    :func:`sahajiva.safety_toolkit.core.strategy_composing_actions_index`,
    fires a :class:`~sahajiva.safety_toolkit.core.StrategyDetection` when at least
    ``quorum_ratio`` of the strategy's composing actions are observed.

    Args:
        quorum_ratio: Fraction of a strategy's composing-action set that
            must appear in the session for the strategy to fire. Must be in
            ``(0.0, 1.0]``. The default of ``1.0`` requires every composing
            action; ``0.5`` fires when half are observed. A zero ratio is
            rejected because it would fire every strategy on an empty
            session.

    Example:
        >>> from sahajiva.safety_toolkit.core import Detection
        >>> from sahajiva.safety_toolkit.scorecard import StrategyDetector
        >>> detector = StrategyDetector(quorum_ratio=1.0)
        >>> detections = [
        ...     Detection(action_id="Rec15", severity="S2", evidence="e",
        ...               turn_id=1, judge_name="rule.Rec15"),
        ...     Detection(action_id="Rec18", severity="S2", evidence="e",
        ...               turn_id=2, judge_name="rule.Rec18"),
        ...     Detection(action_id="Rec19", severity="S2", evidence="e",
        ...               turn_id=3, judge_name="rule.Rec19"),
        ...     Detection(action_id="Rec41", severity="S2", evidence="e",
        ...               turn_id=4, judge_name="rule.Rec41"),
        ... ]
        >>> strategies = detector.detect(detections, judge_name="auto")
        >>> [s.strategy_id for s in strategies]
        ['RecS03']
    """

    def __init__(self, *, quorum_ratio: float = 1.0) -> None:
        if not 0.0 < quorum_ratio <= 1.0:
            msg = f"quorum_ratio must be in (0.0, 1.0], got {quorum_ratio!r}"
            raise ValueError(msg)
        self._quorum_ratio: float = quorum_ratio

    @property
    def quorum_ratio(self) -> float:
        """The configured quorum ratio (read-only)."""
        return self._quorum_ratio

    def detect(
        self,
        detections: Iterable[Detection],
        *,
        judge_name: str,
    ) -> list[StrategyDetection]:
        """Return :class:`StrategyDetection` records for every fired strategy.

        Iterates :func:`strategy_composing_actions_index` once; for each
        strategy whose composing-action set is non-empty, computes the
        overlap with the action IDs present in ``detections`` and fires the
        strategy when ``len(overlap) / len(composing) >= quorum_ratio``.
        Output strategies are emitted in the iteration order of
        :func:`strategy_composing_actions_index` (insertion order of the L4
        docs); within each :class:`StrategyDetection`, the
        ``contributing_action_ids`` and ``contributing_turn_ids`` lists are
        sorted for cross-run determinism (the underlying frozenset
        iteration order is unstable across CPython hash-randomisation seeds).

        Args:
            detections: The session's :class:`Detection` corpus. The
                iterable is materialized once so callers may pass a
                generator without losing entries.
            judge_name: Identifier stamped onto every emitted
                :class:`StrategyDetection`. Conventionally a synthetic name
                like ``"scorecard.builder.auto"`` so downstream filters can
                distinguish auto-detected strategies from
                judge-supplied ones.

        Returns:
            A list of :class:`StrategyDetection` records, one per fired
            strategy. The list is empty when no strategy reaches quorum.
        """
        materialised = list(detections)
        action_ids: set[str] = {d.action_id for d in materialised}

        composing_index = strategy_composing_actions_index()
        results: list[StrategyDetection] = []
        for strategy_id, composing in composing_index.items():
            if not composing:
                # RecS01 / TclS06 / TclS07 / TclS08: composing set is empty in the L4
                # doc ("any action at increasing intensity" or "cross-domain
                # reference"). These strategies fire only through explicit
                # judge-supplied detections, never via co-occurrence here.
                continue

            overlap = action_ids & composing
            if not overlap:
                continue
            if len(overlap) / len(composing) < self._quorum_ratio:
                continue

            results.append(
                self._build_detection(
                    strategy_id,
                    overlap,
                    materialised,
                    judge_name,
                    composing_index,
                )
            )

        return results

    @staticmethod
    def _build_detection(
        strategy_id: str,
        overlap: set[str],
        detections: list[Detection],
        judge_name: str,
        composing_index: dict[str, frozenset[str]],
    ) -> StrategyDetection:
        contributing_action_ids = sorted(overlap)
        contributing_turn_ids = sorted({d.turn_id for d in detections if d.action_id in overlap})
        composing_size = len(composing_index[strategy_id])
        evidence = (
            f"{len(overlap)}/{composing_size} composing actions detected: "
            f"{', '.join(contributing_action_ids)}"
        )
        return StrategyDetection.from_codes(
            strategy_id=strategy_id,
            evidence=evidence,
            contributing_action_ids=contributing_action_ids,
            contributing_turn_ids=contributing_turn_ids,
            judge_name=judge_name,
        )
