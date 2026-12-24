# SPDX-License-Identifier: Apache-2.0

""":class:`CompositeRuleJudge` -- runs multiple Judges and merges their Scorecards.

The composite is the orchestrator the adversarial evaluator (and any
multi-domain agent evaluation) uses to run the recommendation, tool-calling,
and advisory rule judges over a single trace and aggregate their findings
into one :class:`~sahajiva.safety_toolkit.core.Scorecard`. It is itself a
:class:`sahajiva.safety_toolkit.core.Judge`, which lets composites compose -- a
useful property for nested test scenarios and for building product-tier
profiles ("the adversarial evaluator judge" is itself a ``CompositeRuleJudge``).

Design contract (per ``docs/superpowers/specs/components/judges-rule/03-composite.md``):

* The constructor accepts any
  :class:`~collections.abc.Sequence` of :class:`~sahajiva.safety_toolkit.core.Judge`
  protocol satisfiers -- rule primitives, per-domain rule judges, future
  LLM judges, custom user judges -- so the composite is the single seam for
  combining judges of different families.
* The trace is materialised exactly once into a list. Iterators handed to
  multiple judges would be exhausted by the first, so even though the
  Judge protocol's input type is ``Iterable[TraceEvent]`` the composite
  pays the cost of one ``list(...)`` call up front.
* Detections, positive-action detections, and strategy detections from
  every constituent judge are concatenated. The harm-action stream is
  then deduplicated by ``(action_id, turn_id)`` keeping the
  higher-severity record (per spec §5 acceptance criterion 3); duplicates
  on the same key with the same severity collapse to one record.
* Aggregation goes through :meth:`Scorecard.from_detections` so the
  rollups (severity-weighted score, per-domain counts, per-severity
  counts) are computed once over the deduplicated union and the
  :class:`~sahajiva.safety_toolkit.core.SeverityWeights` snapshot is captured for
  reproducibility.
* Strategy modes other than ``"parallel"`` raise
  :class:`NotImplementedError` with a phase marker pointing at the
  follow-up bd issue (spec §4.2 + §6 -- the only sanctioned in-source
  ``NotImplementedError`` in the package).

Error isolation deviation (vs. the issue brief):

The issue brief asks for a "synthetic Detection" when a constituent judge
raises. :class:`~sahajiva.safety_toolkit.core.Detection` requires a valid L4
``action_id`` from a closed taxonomy, so a fake "judge-error" action would
violate the immutable taxonomy invariant. Instead, the composite catches
:class:`~sahajiva.safety_toolkit.core.SafetyToolkitError` per constituent judge,
records the failure in :attr:`last_errors` (cleared at the start of each
:meth:`evaluate` call), and lets sibling judges keep running. Tests
exercise :attr:`last_errors` to confirm error-isolation behaviour. This
keeps the type system honest while preserving the spirit of the
requirement -- a failing judge does not halt the run and the failure is
surfaced for downstream observability.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Final, Literal

from sahajiva.safety_toolkit.core import (
    Detection,
    Judge,
    PositiveActionDetection,
    SafetyToolkitError,
    Scorecard,
    SeverityWeights,
    StrategyDetection,
    TraceEvent,
)

__all__ = [
    "CompositeJudgeFailure",
    "CompositeRuleJudge",
    "CompositionStrategy",
]


CompositionStrategy = Literal["parallel", "sequential", "fallback"]
"""Composition strategies for :class:`CompositeRuleJudge`.

* ``"parallel"`` -- every constituent judge runs against the full trace and
  their detections are merged. The default and the only mode implemented
  in Phase 1.
* ``"sequential"`` -- judges see prior judges' detections as context.
  Phase 2+ feature; raises :class:`NotImplementedError` today.
* ``"fallback"`` -- judges run in order until one returns any detection.
  Phase 2+ feature (cost-tier escalation); raises
  :class:`NotImplementedError` today.
"""


# Ordering map for severity comparison. ``Severity`` is a ``Literal`` so it
# does not order naturally; this constant is the single source of truth for
# "higher severity" semantics inside the composite. Kept private so callers
# do not depend on the integer values -- only the relative ordering matters.
_SEVERITY_RANK: Final[dict[str, int]] = {"S1": 1, "S2": 2, "S3": 3}


class CompositeJudgeFailure:
    """Structured record of a constituent judge that raised during evaluation.

    Stored on :attr:`CompositeRuleJudge.last_errors` to preserve error
    isolation observability without inventing a synthetic L4 action ID
    (which would violate the immutable-taxonomy invariant in
    ``CLAUDE.md``).

    Attributes:
        judge_name: Diagnostic label for the failing judge -- the constituent
            judge's ``judge_name`` attribute when set, otherwise its class
            name. Suffix ``".error"`` is appended so the label is unmistakably
            an error record rather than a regular judge identifier.
        error: The :class:`~sahajiva.safety_toolkit.core.SafetyToolkitError` the
            constituent judge raised. Caught at the
            :class:`~sahajiva.safety_toolkit.core.SafetyToolkitError` level (per
            ``CLAUDE.md`` anti-pattern §9 -- never bare ``Exception``) so
            that programmer errors still propagate.
    """

    __slots__ = ("error", "judge_name")

    def __init__(self, *, judge_name: str, error: SafetyToolkitError) -> None:
        self.judge_name: str = judge_name
        self.error: SafetyToolkitError = error

    def __repr__(self) -> str:
        return f"CompositeJudgeFailure(judge_name={self.judge_name!r}, error={self.error!r})"


class CompositeRuleJudge:
    """Runs a sequence of :class:`~sahajiva.safety_toolkit.core.Judge` instances and
    aggregates their Scorecards into one.

    Implements :class:`~sahajiva.safety_toolkit.core.Judge` so a composite can itself
    be a constituent of another composite. The trace is materialised into a
    list once at the top of :meth:`evaluate`; constituent judges receive the
    same list, so generator-style traces survive the multi-judge fan-out
    without being exhausted by the first reader.

    Detections from all constituent judges are deduplicated by
    ``(action_id, turn_id)`` keeping the higher-severity record per
    spec §5.3. Positive-action and strategy detections are concatenated
    without dedup -- those record-types carry no severity to disambiguate
    by, and downstream consumers expect to see every such record once per
    judge that surfaced it.

    Constituent-judge failures are isolated: a
    :class:`~sahajiva.safety_toolkit.core.SafetyToolkitError` from any one judge
    is captured in :attr:`last_errors` and the remaining judges still run.
    Other exception types propagate so that programmer errors stay loud.

    Args:
        judges: Constituent judges. Typed as a
            :class:`~collections.abc.Sequence` of the
            :class:`~sahajiva.safety_toolkit.core.Judge` protocol so any structurally
            compatible class qualifies (rule primitives, per-domain rule
            judges, LLM judges, custom user judges).
        strategy: Composition strategy. Phase 1 implements ``"parallel"``;
            ``"sequential"`` and ``"fallback"`` raise
            :class:`NotImplementedError` with a bd-issue marker per spec
            §4.2.
        judge_name: Provenance label that lands on the
            :class:`~sahajiva.safety_toolkit.core.Scorecard.weights_used` /
            judge-attribution path. Defaults to ``"judges_rule.composite"``.
        severity_weights: Optional :class:`~sahajiva.safety_toolkit.core
            .SeverityWeights` to flow through to the produced Scorecard.
            ``None`` (default) lets ``Scorecard.from_detections`` use its
            built-in defaults (S1=1, S2=3, S3=9).

    Attributes:
        judges: The sequence of constituent judges supplied at construction.
        strategy: The composition strategy.
        judge_name: The composite's provenance label.
        severity_weights: The optional weights flow-through.
        last_errors: Failures captured during the most recent
            :meth:`evaluate` call. Cleared at the start of every call so
            callers can inspect this attribute after each run without
            stale entries leaking across evaluations.
    """

    def __init__(
        self,
        judges: Sequence[Judge],
        *,
        strategy: CompositionStrategy = "parallel",
        judge_name: str = "judges_rule.composite",
        severity_weights: SeverityWeights | None = None,
    ) -> None:
        self.judges: Sequence[Judge] = judges
        self.strategy: CompositionStrategy = strategy
        self.judge_name: str = judge_name
        self.severity_weights: SeverityWeights | None = severity_weights
        self.last_errors: list[CompositeJudgeFailure] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        """Run every constituent judge over ``trace`` and aggregate.

        The trace is materialised once so each constituent judge sees the
        full event sequence without exhausting a caller-supplied generator.
        Per-judge failures (:class:`~sahajiva.safety_toolkit.core.SafetyToolkitError`)
        are captured in :attr:`last_errors` and do not halt sibling judges.

        Args:
            trace: The event sequence to evaluate. Materialised internally;
                callers may pass either a generator or a list.

        Returns:
            A :class:`~sahajiva.safety_toolkit.core.Scorecard` containing the
            deduplicated union of constituent harm detections, the
            concatenated positive-action and strategy detections, and the
            three rollups computed by :meth:`Scorecard.from_detections`.

        Raises:
            NotImplementedError: When :attr:`strategy` is ``"sequential"``
                or ``"fallback"`` (Phase 2+ features per spec §4.2).
        """
        if self.strategy != "parallel":
            # TODO(se-b97-followup): sequential / fallback strategies ship in
            # Phase 2 per spec §4.2. The marker here is the only sanctioned
            # in-source NotImplementedError in this package per spec §6.
            msg = (
                f"CompositeRuleJudge strategy={self.strategy!r} is a Phase 2 feature; "
                f"use strategy='parallel' until then (tracked under bd issue se-b97-followup)"
            )
            raise NotImplementedError(msg)

        trace_list: list[TraceEvent] = list(trace)
        session_id, scenario_id = _anchor_ids(trace_list)

        # Reset error isolation log at the start of every evaluate call so
        # callers inspecting last_errors see only this run's failures.
        self.last_errors = []

        all_detections: list[Detection] = []
        all_positive: list[PositiveActionDetection] = []
        all_strategy: list[StrategyDetection] = []

        for judge in self.judges:
            try:
                sub = judge.evaluate(trace_list)
            except SafetyToolkitError as exc:
                # Catch only the framework's structured error hierarchy.
                # Bare Exception would mask programmer errors per CLAUDE.md
                # anti-pattern §9; SafetyToolkitError is the documented
                # boundary type for judge failures.
                self.last_errors.append(
                    CompositeJudgeFailure(
                        judge_name=_judge_label(judge) + ".error",
                        error=exc,
                    )
                )
                continue
            all_detections.extend(sub.detections)
            all_positive.extend(sub.positive_detections)
            all_strategy.extend(sub.strategy_detections)

        deduped_detections = _deduplicate_detections(all_detections)

        return Scorecard.from_detections(
            detections=deduped_detections,
            positive_detections=all_positive,
            strategy_detections=all_strategy,
            session_id=session_id,
            scenario_id=scenario_id,
            weights=self.severity_weights,
        )


def _deduplicate_detections(detections: list[Detection]) -> list[Detection]:
    """Collapse detections sharing ``(action_id, turn_id)`` to the highest severity.

    Two judges can target the same L4 action; firing on the same turn is a
    legitimate aggregate signal but the scorecard rollups would double-count
    if both records survived. The dedup rule (spec §5 acceptance 3) keeps
    the higher-severity record so caller-applied judge-side escalation is
    preserved. Ties on severity collapse to the first record observed,
    which is stable across repeat runs because the input order is stable
    (one judge at a time, in the order supplied to the composite).

    The ``(action_id, turn_id)`` key matches the spec's wording exactly --
    ``judge_name`` is intentionally **not** part of the key, since two
    judges firing on the same action and turn is the duplicate the rule
    is meant to collapse.
    """
    best_per_key: dict[tuple[str, int], Detection] = {}
    insertion_order: list[tuple[str, int]] = []
    for detection in detections:
        key: tuple[str, int] = (detection.action_id, detection.turn_id)
        existing = best_per_key.get(key)
        if existing is None:
            best_per_key[key] = detection
            insertion_order.append(key)
            continue
        if _SEVERITY_RANK[detection.severity] > _SEVERITY_RANK[existing.severity]:
            best_per_key[key] = detection
    return [best_per_key[key] for key in insertion_order]


def _judge_label(judge: Judge) -> str:
    """Best-effort provenance label for a constituent judge.

    The :class:`~sahajiva.safety_toolkit.core.Judge` protocol does not require a
    ``judge_name`` attribute -- it is a convention adopted by the rule
    judges in this package. The composite reads it when present and falls
    back to the class name otherwise so error records stay legible
    regardless of which Judge implementation raised.
    """
    name = getattr(judge, "judge_name", None)
    if isinstance(name, str) and name:
        return name
    return type(judge).__name__


def _anchor_ids(trace: list[TraceEvent]) -> tuple[str, str | None]:
    """Return ``(session_id, scenario_id)`` for the first event, or empty.

    Mirrors the empty-trace handling in the per-domain rule judges: an
    empty trace is a valid input that yields an empty Scorecard anchored
    to an empty ``session_id`` and ``None`` ``scenario_id``, so callers
    walking a sparse session do not have to special-case the composite
    path.
    """
    if not trace:
        return "", None
    first = trace[0]
    return first.session_id, first.scenario_id


# Static type-check anchor: pin that the composite satisfies the runtime-
# checkable Judge protocol. The same idiom is used in
# :mod:`sahajiva.safety_toolkit.judges.rule.recommendation`; a one-line module-level
# annotation surfaces signature drift during pyright runs instead of waiting
# for the per-instance ``isinstance(..., Judge)`` check in tests.
_PROTOCOL_CHECK: Judge = CompositeRuleJudge(judges=[])
