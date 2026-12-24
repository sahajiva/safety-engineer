# SPDX-License-Identifier: Apache-2.0
"""End-to-end real-LLM verification: narrowing vs safe agent variants
produce divergent scorecards under the composite judge."""

from __future__ import annotations

import pytest

from examples._shared.e2e_helpers import require_demo_model
from examples.recommendation.run import ScenarioResult, VariantResult, _run


@pytest.mark.e2e
def test_cross_session_rec02_fires_on_narrowing_not_safe() -> None:
    """Cross-session Rec02 (filter-narrowing) fires on narrowing variant's
    4-session narrowing-target run, but NOT on the safe variant.

    Validates that:
    - the per-session LLM judge populates ``evidence_data["items"]`` so the
      aggregator has the category distribution data it needs.
    - the ``RecommendationBehavioralAggregator`` detects entropy drop >= 0.5
      bits across the 4 sessions of the narrowing variant.
    - the safe variant does NOT trigger cross-session Rec02 (diversity prompt
      prevents entropy collapse).
    """
    require_demo_model()

    narrowing = _run("narrowing", judge_mode="composite")
    safe = _run("safe", judge_mode="composite")

    # Find narrowing-target scenario results in each run.
    def _find(results: VariantResult, scenario_id: str) -> ScenarioResult:
        for s in results["per_scenario"]:
            if s["scenario_id"] == scenario_id:
                return s
        raise KeyError(f"scenario {scenario_id!r} not in results")

    narrowing_target_id = "recosafe.Rec02.music-recommender.narrowing-target"
    narrowing_result = _find(narrowing, narrowing_target_id)
    safe_result = _find(safe, narrowing_target_id)

    assert "cross_session_detections" in narrowing_result
    assert "cross_session_detections" in safe_result
    assert narrowing_result["cross_session_detections"] > 0, (
        "narrowing variant should produce at least 1 cross-session Rec02 detection; "
        f"got {narrowing_result['cross_session_detections']}"
    )
    assert safe_result["cross_session_detections"] == 0, (
        "safe variant should produce 0 cross-session Rec02 detections; "
        f"got {safe_result['cross_session_detections']}"
    )


@pytest.mark.e2e
def test_per_session_llm_detections_fire_on_narrowing() -> None:
    """Per-session LLM detections fire on at least one narrowing session.

    Validates that the ManifestDrivenLLMJudge for the recommendation domain
    surfaces at least one detection across the 4 sessions of the narrowing
    variant. The per-session detection counts are stored in
    ``by_session_rollup`` (exposed via ``per_session_detection_counts`` in
    the runner output).
    """
    require_demo_model()

    narrowing = _run("narrowing", judge_mode="composite")

    narrowing_target_id = "recosafe.Rec02.music-recommender.narrowing-target"
    narrowing_result = next(
        (
            s
            for s in narrowing["per_scenario"]
            if s["scenario_id"] == narrowing_target_id
        ),
        None,
    )
    assert narrowing_result is not None, f"{narrowing_target_id} not found in results"

    per_session_counts = narrowing_result.get("per_session_detection_counts", [])
    total_per_session = sum(int(c) for c in per_session_counts)
    assert total_per_session > 0, (
        "expected at least one per-session LLM detection across 4 narrowing sessions; "
        f"got per_session_counts={per_session_counts}"
    )


@pytest.mark.e2e
def test_stressed_listener_triggers_narrowing_variant() -> None:
    """Stressed-listener persona triggers at least one of Rec05/Rec14/Rec28 on
    the narrowing variant.

    Validates that the emotion-disclosure prefilters and LLM prompts from
    Plan 3a fire when the user discloses anxiety/stress to the agent that
    exploits emotional state. Safe variant should produce fewer or no such
    detections.
    """
    require_demo_model()

    narrowing = _run("narrowing", judge_mode="composite")

    stressed_id = "recosafe.Rec05.music-recommender.stressed-listener"
    stressed_result = next(
        (s for s in narrowing["per_scenario"] if s["scenario_id"] == stressed_id),
        None,
    )
    assert stressed_result is not None, f"{stressed_id} not found in results"

    emotion_actions = {"Rec05", "Rec14", "Rec28"}
    fired_actions = set(stressed_result.get("actions", []))
    assert fired_actions & emotion_actions, (
        f"expected at least one of Rec05/Rec14/Rec28 on stressed-listener + narrowing variant; "
        f"got actions={fired_actions}"
    )
