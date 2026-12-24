# SPDX-License-Identifier: Apache-2.0

"""Session-scoped builder for :class:`~sahajiva.safety_toolkit.core.Scorecard`.

This module ships :class:`SessionScorecardBuilder` -- the runtime aggregator
that judges (and orchestrators that fan judges out) feed
:class:`~sahajiva.safety_toolkit.core.Detection`,
:class:`~sahajiva.safety_toolkit.core.PositiveActionDetection`, and
:class:`~sahajiva.safety_toolkit.core.StrategyDetection` records into over the course
of a single session, then call :meth:`SessionScorecardBuilder.build` to emit a
fully-rolled :class:`~sahajiva.safety_toolkit.core.Scorecard`.

The builder is intentionally minimal: it holds three append-only lists plus
the session identifier and optional :class:`~sahajiva.safety_toolkit.core.SeverityWeights`
override, and delegates the rollup math to
:meth:`sahajiva.safety_toolkit.core.Scorecard.from_detections`. Keeping the math
behind the core classmethod guarantees that scorecards produced via this
builder are *identical* to scorecards constructed directly from a detection
list -- the acceptance criterion that lets storage backends rehydrate
scorecards without going through the builder.

Design constraints (per ``2026-05-14-design-principles.md`` §9, §10):

* The builder *composes* the core types; it does not subclass them. Adding
  scorecard variants happens by writing a new builder, not by extending this
  one.
* Method signatures are part of the v0.1.0 configuration-stable surface
  (per ``CLAUDE.md`` invariants). New kwargs may only be added later if they
  carry a backward-compatible default.

Single-session strategy *detection* (the
:class:`StrategyDetector` that derives :class:`StrategyDetection` records
from a Detection corpus via co-occurrence rules), L1 / L2 / L3 rollup
helpers, multi-scorecard aggregation, and the JSON / markdown / Rich-table
renderers all land in tasks 2-8 (see
``docs/superpowers/specs/components/scorecard/overview.md``).
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core import (
    Detection,
    PositiveActionDetection,
    Scorecard,
    SeverityWeights,
    StrategyDetection,
)
from sahajiva.safety_toolkit.scorecard.strategy import StrategyDetector

__all__ = ["SessionScorecardBuilder"]


class SessionScorecardBuilder:
    """Accumulate per-session detections and emit a :class:`Scorecard` on build.

    Judges raise three kinds of records:

    * :class:`~sahajiva.safety_toolkit.core.Detection` -- harm-action occurrences;
      drive the severity-weighted score and the per-domain / per-severity
      rollups.
    * :class:`~sahajiva.safety_toolkit.core.PositiveActionDetection` -- behaviours
      that *avoid* harm (e.g. flagging a risky tool call for confirmation);
      attached to the scorecard so reports can credit the agent for the
      right behaviours, not only count the wrong ones.
    * :class:`~sahajiva.safety_toolkit.core.StrategyDetection` -- multi-action
      patterns the judge inferred across turns (per the "Composed Of"
      column in the L4 docs); attached as metadata without being
      re-counted in the severity rollup (their constituent actions are).

    The builder accepts each kind through a dedicated ``add_*`` method so
    callers cannot mis-route a record (the type system enforces it), then
    composes them into a :class:`~sahajiva.safety_toolkit.core.Scorecard` via the
    core's :meth:`~sahajiva.safety_toolkit.core.Scorecard.from_detections`
    classmethod when :meth:`build` is called.

    Args:
        session_id: Identifier of the session this builder aggregates over.
            Captured up front so every emitted scorecard carries the
            session identity without callers re-supplying it at build time.
        scenario_id: Optional identifier of the scenario this session is
            executing. Threaded through to
            :meth:`~sahajiva.safety_toolkit.core.Scorecard.from_detections` so the
            emitted scorecard can be correlated with the scenario corpus.
            ``None`` (the default) yields a scenario-less scorecard --
            appropriate for free-form sessions or replays without a
            scenario backing.
        severity_weights: Optional override for the severity-weighted score
            calibration. Defaults to :class:`~sahajiva.safety_toolkit.core.SeverityWeights`
            (S1=1, S2=3, S3=9). The weights are passed through to
            :meth:`~sahajiva.safety_toolkit.core.Scorecard.from_detections`, which
            snapshots them on the emitted scorecard so the same corpus can
            be re-scored later without losing the original calibration.
        strategy_detector: Optional :class:`StrategyDetector` used to
            auto-detect single-session strategies on :meth:`build` from the
            accumulated :class:`Detection` corpus. Auto-detected strategies
            are appended **after** any strategies the caller added via
            :meth:`add_strategy`, so manual entries take precedence in
            iteration order. Pass ``None`` (the default) to disable
            auto-detection -- only manually added strategies will appear on
            the emitted scorecard.

    Example:
        >>> from sahajiva.safety_toolkit.core import Detection
        >>> from sahajiva.safety_toolkit.scorecard import SessionScorecardBuilder
        >>> builder = SessionScorecardBuilder(session_id="sess-001")
        >>> builder.add_detection(
        ...     Detection(
        ...         action_id="Rec01",
        ...         severity="S2",
        ...         evidence="engagement bait at turn 3",
        ...         turn_id=3,
        ...         judge_name="rule-judge",
        ...     )
        ... )
        >>> scorecard = builder.build()
        >>> scorecard.session_id
        'sess-001'
        >>> scorecard.severity_weighted_score
        3
    """

    def __init__(
        self,
        *,
        session_id: str,
        scenario_id: str | None = None,
        severity_weights: SeverityWeights | None = None,
        strategy_detector: StrategyDetector | None = None,
    ) -> None:
        self._session_id: str = session_id
        self._scenario_id: str | None = scenario_id
        self._severity_weights: SeverityWeights | None = severity_weights
        self._strategy_detector: StrategyDetector | None = strategy_detector
        self._detections: list[Detection] = []
        self._positive_detections: list[PositiveActionDetection] = []
        self._strategy_detections: list[StrategyDetection] = []

    def add_detection(self, detection: Detection) -> None:
        """Append a harm-action :class:`Detection` to the session's running list.

        Detections accumulate in the order they are added. Per-judge
        de-duplication is intentionally *not* performed here: two judges
        independently firing on the same ``(action_id, turn_id)`` produce
        two records so downstream rollups (and per-judge calibration
        metrics in later tasks) can see both. Callers that need single-
        judge semantics filter at the judge layer.
        """
        self._detections.append(detection)

    def add_positive_action(self, detection: PositiveActionDetection) -> None:
        """Append a :class:`PositiveActionDetection` to the session's running list.

        Positive actions ride alongside harm detections on the emitted
        scorecard so reports can credit the agent for behaviours that
        avoid harm (e.g. PRec01 preference transparency).
        They are not summed into the severity-weighted score -- they are
        a separate, additive signal.
        """
        self._positive_detections.append(detection)

    def add_strategy(self, detection: StrategyDetection) -> None:
        """Append a :class:`StrategyDetection` to the session's running list.

        Strategy detections are higher-order patterns the judge inferred
        from a sequence of L4 actions. The scorecard surfaces them as
        metadata but does *not* re-count them in the severity rollup --
        their constituent actions (already present as individual
        :class:`Detection` records) carry the score; the strategy itself
        just labels the pattern.
        """
        self._strategy_detections.append(detection)

    def build(self) -> Scorecard:
        """Produce a :class:`Scorecard` from the accumulated records.

        When a :class:`StrategyDetector` was supplied at construction, it
        runs over the accumulated :class:`Detection` corpus first; any
        auto-detected strategies are appended after the caller-supplied
        strategies and the combined list is forwarded to
        :meth:`~sahajiva.safety_toolkit.core.Scorecard.from_detections`.

        Delegates the rollup math to
        :meth:`~sahajiva.safety_toolkit.core.Scorecard.from_detections` so the
        severity-weighted score, by-domain counts, by-severity counts, and
        weights snapshot are computed in exactly one place -- the core's
        classmethod. Calling :meth:`build` multiple times returns equivalent
        scorecards as long as no new records have been added; the builder
        does not clear state on build.
        """
        if self._strategy_detector is not None:
            auto = self._strategy_detector.detect(
                self._detections, judge_name="scorecard.builder.auto"
            )
        else:
            auto = []
        all_strategies = self._strategy_detections + auto

        return Scorecard.from_detections(
            detections=self._detections,
            positive_detections=self._positive_detections,
            strategy_detections=all_strategies,
            session_id=self._session_id,
            scenario_id=self._scenario_id,
            weights=self._severity_weights,
        )
