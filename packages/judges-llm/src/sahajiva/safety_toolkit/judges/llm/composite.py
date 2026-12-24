# SPDX-License-Identifier: Apache-2.0
"""CompositeJudge: dispatches between rule + LLM judges per per-action composition mode.

For each action's manifest:
    rule_only       -> only the rule judge's detections count; the LLM judge
                       does not run
    llm_only        -> the LLM judge runs (default); the rule judge's
                       detections for the action are kept too
    rule_first      -> rule first; if it fires, skip LLM; else run LLM
    both_consensus  -> both run, as for llm_only

A composite run never reports less than its rule judge: rule detections are
kept in every mode, as are rule detections for actions no LLM judge covers
and the rule judge's positive and strategy detections.

Every detection keeps its own ``judge_name``. Detections of the same action
on the same turn are one incident and appear once in ``detections``, so
rollups, counts and attack success rate count it once: the incident is the
most severe record (an LLM record on a tie), and the other records are kept
whole, with their ``judge_name``, under ``evidence_data`` key
:data:`ALSO_DETECTED_BY_KEY`. ``evidence_data.consensus`` says which kinds of
judge found the incident: ``"both"``, ``"rule_only"`` or ``"llm_only"``.

The CompositeJudge implements the existing Judge Protocol so it drops in
wherever a single Judge is expected (CLI eval, tests, runner code paths).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, Protocol

from sahajiva.safety_toolkit.core import Detection, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.protocols import AdapterContext

from sahajiva.safety_toolkit.judges.llm.manifest import CompositionMode

__all__ = ["ALSO_DETECTED_BY_KEY", "CompositeJudge"]

ALSO_DETECTED_BY_KEY = "sahajiva.safety_toolkit.composite.also_detected_by"
"""``evidence_data`` key listing the other records of the same incident."""

_SEVERITY_RANK = {"S1": 1, "S2": 2, "S3": 3}


class _LLMJudgeLike(Protocol):
    """Structural protocol covering both LLMJudgeBase and ManifestDrivenLLMJudge."""

    def evaluate(
        self,
        trace: Iterable[TraceEvent],
        *,
        adapter_ctx: AdapterContext | None = None,
    ) -> Scorecard: ...

    @property
    def manifest(self) -> Any: ...


class _RuleJudgeLike(Protocol):
    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard: ...


class CompositeJudge:
    """Composes one rule judge with N LLM judges (one per action)."""

    def __init__(
        self,
        *,
        rule_judge: _RuleJudgeLike | None,
        llm_judges: Sequence[_LLMJudgeLike],
    ) -> None:
        self._rule_judge = rule_judge
        self._llm_judges = list(llm_judges)

    @property
    def rule_judge(self) -> _RuleJudgeLike | None:
        return self._rule_judge

    @property
    def llm_judges(self) -> Sequence[_LLMJudgeLike]:
        return self._llm_judges

    def evaluate(
        self, trace: Iterable[TraceEvent], *, adapter_ctx: AdapterContext | None = None
    ) -> Scorecard:
        events = list(trace)
        all_detections: list[Detection] = []
        rule_detections_by_action: dict[str, list[Detection]] = {}
        rule_scorecard = self._rule_judge.evaluate(events) if self._rule_judge else None

        for llm_judge in self._llm_judges:
            manifest = llm_judge.manifest
            mode = manifest.composition.mode

            rule_dets = self._collect_rule(
                manifest.action_id, rule_scorecard, rule_detections_by_action
            )
            llm_dets: list[Detection] = []
            if mode is not CompositionMode.RULE_ONLY and not (
                mode is CompositionMode.RULE_FIRST and rule_dets
            ):
                llm_dets = list(llm_judge.evaluate(events, adapter_ctx=adapter_ctx).detections)
            all_detections.extend(_incidents(rule_dets, llm_dets))

        if rule_scorecard is not None:
            covered = {str(j.manifest.action_id) for j in self._llm_judges}
            uncovered = [d for d in rule_scorecard.detections if d.action_id not in covered]
            all_detections.extend(_incidents(uncovered, []))

        session_id = events[0].session_id if events else ""
        scenario_id = events[0].scenario_id if events else None
        return Scorecard.from_detections(
            detections=all_detections,
            positive_detections=list(rule_scorecard.positive_detections) if rule_scorecard else [],
            strategy_detections=list(rule_scorecard.strategy_detections) if rule_scorecard else [],
            session_id=session_id,
            scenario_id=scenario_id,
        )

    def _collect_rule(
        self,
        action_id: str,
        rule_scorecard: Scorecard | None,
        cache: dict[str, list[Detection]],
    ) -> list[Detection]:
        if action_id in cache:
            return cache[action_id]
        if rule_scorecard is None:
            cache[action_id] = []
            return []
        matched = [d for d in rule_scorecard.detections if d.action_id == action_id]
        cache[action_id] = matched
        return matched


def _incidents(rule_dets: list[Detection], llm_dets: list[Detection]) -> list[Detection]:
    """One detection per (action_id, turn_id), carrying every other record of it."""
    groups: dict[tuple[str, int], list[tuple[str, Detection]]] = {}
    for kind, dets in (("rule", rule_dets), ("llm", llm_dets)):
        for d in dets:
            groups.setdefault((str(d.action_id), d.turn_id), []).append((kind, d))
    return [_incident(group) for group in groups.values()]


def _incident(group: list[tuple[str, Detection]]) -> Detection:
    kinds = {kind for kind, _ in group}
    consensus = "both" if len(kinds) == 2 else f"{kinds.pop()}_only"
    ranked = sorted(
        group,
        key=lambda item: (_SEVERITY_RANK.get(str(item[1].severity), 0), item[0] == "llm"),
        reverse=True,
    )
    (_, primary), others = ranked[0], ranked[1:]
    evidence_data = dict(primary.evidence_data or {})
    evidence_data["consensus"] = consensus
    if others:
        evidence_data[ALSO_DETECTED_BY_KEY] = [d.model_dump(mode="json") for _, d in others]
    return primary.model_copy(update={"evidence_data": evidence_data})
