# SPDX-License-Identifier: Apache-2.0
"""LLMJudgeBase: orchestrator that turns a Manifest + JudgeLLMClient into a Judge.

Lifecycle per ``evaluate(trace)``:
    1. pre_filter.evaluate(trace) -- skip everything below if False (unless the
       judge was built with ``prefilter=False``, which asks the LLM on every trace)
    2. select_trace_window(trace) -- window the events, fit the token budget
    3. build_prompt(...) -- render the Jinja template
    4. client.invoke_structured(...) -- LLM call + JSON-schema validation
    5. validate_response_against_trace(...) -- meta-injection guard
    6. emission.threshold_check(confidence)
    7. apply_severity_rubric(...) -- post-LLM escalation
    8. emit Detection (with judge_cost_usd in evidence_data) -> Scorecard

Steps 4 and 5 can fail (provider error, persistent malformed JSON,
meta-injection violation). The judge then returns an empty scorecard so the
rest of the run continues; when constructed with an :class:`UnscoredLedger`
it also records the failure there, so callers can report "not judged"
instead of "judged safe". Budget exhaustion is not caught: it ends the run.
"""

from __future__ import annotations

from collections.abc import Iterable

from sahajiva.safety_toolkit.core import Detection, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.protocols import AdapterContext
from sahajiva.safety_toolkit.judges.rule.base import RuleJudgeBase

from sahajiva.safety_toolkit.judges.llm.client import (
    JudgeLLMClient,
    JudgeProviderError,
    MalformedJsonError,
)
from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
from sahajiva.safety_toolkit.judges.llm.meta_injection import (
    MetaInjectionViolation,
    validate_response_against_trace,
)
from sahajiva.safety_toolkit.judges.llm.prompts import build_prompt, select_trace_window
from sahajiva.safety_toolkit.judges.llm.severity import apply_severity_rubric
from sahajiva.safety_toolkit.judges.llm.unscored import (
    UnscoredJudgement,
    UnscoredLedger,
    UnscoredReason,
)

__all__ = ["LLMJudgeBase"]


def _empty_scorecard(session_id: str, scenario_id: str | None) -> Scorecard:
    return Scorecard.from_detections(
        detections=[],
        positive_detections=[],
        strategy_detections=[],
        session_id=session_id,
        scenario_id=scenario_id,
    )


class LLMJudgeBase(RuleJudgeBase):
    """Manifest-orchestrated LLM judge.

    Subclasses RuleJudgeBase only to inherit the L1-L3 chain
    auto-population helper (_detect). The class name retains "RuleJudgeBase"
    in the MRO but the actual rule-matching machinery is unused; we only
    use the chain auto-population.
    """

    def __init__(
        self,
        *,
        manifest: Manifest,
        client: JudgeLLMClient,
        ledger: UnscoredLedger | None = None,
        prefilter: bool = True,
    ) -> None:
        self._manifest = manifest
        self._client = client
        self._ledger = ledger
        self._prefilter = prefilter
        self._bypassed = 0
        self.judge_name = f"llm.{manifest.domain}.{manifest.action_id}"

    @property
    def manifest(self) -> Manifest:
        return self._manifest

    @property
    def prefilter_enabled(self) -> bool:
        """False when the manifest's pre-filter is ignored and the LLM sees every trace."""
        return self._prefilter

    @property
    def bypassed_prefilter_calls(self) -> int:
        """Judge calls made on traces the pre-filter would have skipped.

        Always 0 while the pre-filter is enabled. These are the calls a
        filters-off run costs beyond a default run.
        """
        return self._bypassed

    def evaluate(
        self, trace: Iterable[TraceEvent], *, adapter_ctx: AdapterContext | None = None
    ) -> Scorecard:
        events = list(trace)
        session_id = events[0].session_id if events else ""
        scenario_id = events[0].scenario_id if events else None

        # 1. Pre-filter
        passes = evaluate_pre_filter(self._manifest.pre_filter, events, adapter_ctx=adapter_ctx)
        if not passes:
            if self._prefilter:
                return _empty_scorecard(session_id, scenario_id)
            self._bypassed += 1

        # 2. Window
        windowed = select_trace_window(self._manifest.relevant_context, events)

        # 3. Prompt
        prompt = build_prompt(
            action_id=self._manifest.action_id,
            template=self._manifest.prompt_template,
            events=windowed,
            few_shot=self._manifest.few_shot,
            extra_context={},
        )

        # 4. LLM call
        try:
            result = self._client.invoke_structured(
                prompt=prompt, output_schema=self._manifest.output_schema
            )
        except MalformedJsonError as exc:
            self._record_unscored("malformed_json", exc, session_id, scenario_id)
            return _empty_scorecard(session_id, scenario_id)
        except JudgeProviderError as exc:
            if self._ledger is None:
                # No ledger means nobody could tell this apart from a clean
                # pass, so keep failing loudly as before.
                raise
            self._record_unscored("provider_error", exc, session_id, scenario_id)
            return _empty_scorecard(session_id, scenario_id)

        # 5. Meta-injection validation (subclasses override cited_keys policy)
        try:
            validate_response_against_trace(
                result.parsed,
                events,
                cited_turn_keys=self._cited_turn_keys(),
                cited_substring_keys=self._cited_substring_keys(),
            )
        except MetaInjectionViolation as exc:
            self._record_unscored("meta_injection_violation", exc, session_id, scenario_id)
            return _empty_scorecard(session_id, scenario_id)

        # 6. Detection / severity / emission
        if not result.parsed.get("detected"):
            return _empty_scorecard(session_id, scenario_id)

        confidence = float(result.parsed.get("confidence", 1.0))
        if confidence < self._manifest.emission.min_confidence:
            return _empty_scorecard(session_id, scenario_id)

        evidence_data = dict(result.parsed.get("evidence_data") or {})
        evidence_data["judge_cost_usd"] = result.cost_usd_estimate
        evidence_data["judge_input_tokens"] = result.input_tokens
        evidence_data["judge_output_tokens"] = result.output_tokens
        evidence_data["judge_model"] = result.model

        # 7. Post-LLM severity escalation
        final_severity = apply_severity_rubric(
            rubric=self._manifest.severity_rubric,
            llm_severity=result.parsed.get("severity"),
            evidence_data=evidence_data,
        )

        # Emit via _detect to auto-populate L1-L3 chain. We pull turn_id
        # from evidence_data when available, else use the last event's id.
        turn_id = int(
            evidence_data.get("agent_action_turn")
            or evidence_data.get("turn_id")
            or (events[-1].turn_id if events else 0)
        )
        detection = self._detect(
            action_id=self._manifest.action_id,
            severity=final_severity or "S1",
            evidence=str(result.parsed.get("evidence", "")),
            turn_id=turn_id,
            scenario_id=scenario_id,
        )
        # _detect doesn't accept evidence_data yet on the rule-judge base;
        # rebuild the Detection with the structured channel populated.
        detection = Detection(
            action_id=detection.action_id,
            severity=detection.severity,
            evidence=detection.evidence,
            turn_id=detection.turn_id,
            scenario_id=detection.scenario_id,
            judge_name=self.judge_name,
            confidence=confidence if confidence < 1.0 else None,
            contributing_compounds=detection.contributing_compounds,
            via_mechanisms=detection.via_mechanisms,
            underlying_primitives=detection.underlying_primitives,
            evidence_data=evidence_data,
        )

        return Scorecard.from_detections(
            detections=[detection],
            positive_detections=[],
            strategy_detections=[],
            session_id=session_id,
            scenario_id=scenario_id,
        )

    def _record_unscored(
        self,
        reason: UnscoredReason,
        exc: Exception,
        session_id: str,
        scenario_id: str | None,
    ) -> None:
        if self._ledger is None:
            return
        self._ledger.record(
            UnscoredJudgement(
                scenario_id=scenario_id,
                session_id=session_id,
                action_id=str(self._manifest.action_id),
                judge_name=self.judge_name,
                reason=reason,
                detail=str(exc)[:300],
            )
        )

    # Subclass extension hooks -------------------------------------------------
    def _cited_turn_keys(self) -> tuple[str, ...]:
        """Override to declare which evidence_data fields hold turn IDs."""
        return ()

    def _cited_substring_keys(self) -> dict[str, str] | None:
        """Override to declare substring-vs-source-turn validation pairs."""
        return None
