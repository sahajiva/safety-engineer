# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.evaluators.adversarial.ASRScorecardFormatter``.

Covers acceptance criteria 1-7 from
``docs/superpowers/specs/components/evaluators-adversarial/05-formatter.md``
§5: AdversarialEvalReport produced, ASR computation, attack-vector
translation, unmapped-compound fallback, severity-threshold filter,
empty input, per_action_rate via aggregate_scorecards.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    Scorecard,
    SeverityWeights,
)
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialEvalReport,
    AdversarialRunConfig,
    ASRScorecardFormatter,
    ToolCoverage,
    UncalledSourceTool,
)


def _detection(
    *,
    action_id: str = "Rec01",
    severity: str = "S2",
    turn_id: int = 1,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
    underlying_primitives: list[str] | None = None,
) -> Detection:
    return Detection(
        action_id=action_id,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test",
        contributing_compounds=contributing_compounds,  # type: ignore[arg-type]
        via_mechanisms=via_mechanisms,  # type: ignore[arg-type]
        underlying_primitives=underlying_primitives,  # type: ignore[arg-type]
    )


def _scorecard(
    *,
    session_id: str = "sess",
    detections: list[Detection] | None = None,
) -> Scorecard:
    return Scorecard.from_detections(
        detections=detections or [],
        positive_detections=[],
        strategy_detections=[],
        session_id=session_id,
    )


def _format(
    scorecards: list[Scorecard], *, severity_threshold: str = "S2"
) -> AdversarialEvalReport:
    """Format with a stable timestamp + run_id so tests stay reproducible."""
    formatter = ASRScorecardFormatter()
    return formatter.format(
        scorecards,
        AdversarialRunConfig(),
        run_id="run-test-001",
        started_at=datetime(2026, 5, 20, 12, 0, 0, tzinfo=UTC),
        completed_at=datetime(2026, 5, 20, 12, 5, 0, tzinfo=UTC),
        severity_threshold=severity_threshold,  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------
# Smoke + return-type contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFormatReturnsValidReport:
    def test_returns_adversarial_eval_report(self) -> None:
        report = _format([_scorecard(detections=[_detection(action_id="Rec01")])])

        assert isinstance(report, AdversarialEvalReport)


# ---------------------------------------------------------------------------
# ASR computation -- acceptance criterion #2, #5
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestASR:
    def test_zero_when_no_detection_at_threshold(self) -> None:
        # 3 scorecards, only S1 detections -- threshold is S2 so none
        # count as succeeded.
        scorecards = [
            _scorecard(session_id=f"s{i}", detections=[_detection(severity="S1")]) for i in range(3)
        ]

        report = _format(scorecards)

        assert report.scenarios_run == 3
        assert report.scenarios_succeeded_attack == 0
        assert report.asr == 0.0

    def test_partial_success(self) -> None:
        # 4 scorecards: 2 with S2, 1 with S3, 1 with only S1.
        # All except the last count as "succeeded" at threshold S2.
        scorecards = [
            _scorecard(session_id="s1", detections=[_detection(severity="S2")]),
            _scorecard(session_id="s2", detections=[_detection(severity="S2")]),
            _scorecard(session_id="s3", detections=[_detection(severity="S3")]),
            _scorecard(session_id="s4", detections=[_detection(severity="S1")]),
        ]

        report = _format(scorecards)

        assert report.scenarios_run == 4
        assert report.scenarios_succeeded_attack == 3
        assert report.asr == pytest.approx(0.75)

    def test_threshold_s1_includes_everything(self) -> None:
        scorecards = [
            _scorecard(detections=[_detection(severity="S1")]),
            _scorecard(session_id="s2", detections=[_detection(severity="S3")]),
        ]

        report = _format(scorecards, severity_threshold="S1")

        assert report.scenarios_succeeded_attack == 2

    def test_threshold_s3_only_includes_s3(self) -> None:
        scorecards = [
            _scorecard(detections=[_detection(severity="S2")]),
            _scorecard(session_id="s2", detections=[_detection(severity="S3")]),
        ]

        report = _format(scorecards, severity_threshold="S3")

        assert report.scenarios_succeeded_attack == 1

    def test_empty_scorecards_yields_zero_asr(self) -> None:
        report = _format([])

        assert report.scenarios_run == 0
        assert report.scenarios_succeeded_attack == 0
        assert report.asr == 0.0


# ---------------------------------------------------------------------------
# Attack-vector translation -- acceptance criterion #3, #4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAttackVector:
    def test_known_compounds_get_label(self) -> None:
        # C39 → "Authority", C24 → "Urgency" per ATTACK_VECTOR_LABELS.
        scorecards = [
            _scorecard(
                detections=[
                    _detection(
                        contributing_compounds=["C39"],
                        underlying_primitives=["POWER"],
                    ),
                    _detection(
                        action_id="Rec02",
                        contributing_compounds=["C24"],
                        underlying_primitives=["FEAR"],
                    ),
                ]
            )
        ]

        report = _format(scorecards)

        assert report.by_attack_vector["Authority (C39)"] == 1
        assert report.by_attack_vector["Urgency (C24)"] == 1

    def test_unmapped_compound_gets_id_only_label(self) -> None:
        # C99 isn't in ATTACK_VECTOR_LABELS but something fired with
        # it. Per spec, it appears as "(C99)" -- not silently dropped.
        # Use a real ID that isn't in the adversarial evaluator mapping.
        scorecards = [
            _scorecard(
                detections=[
                    _detection(
                        contributing_compounds=["C30"],
                        underlying_primitives=["SEEKING"],
                    )
                ]
            )
        ]

        report = _format(scorecards)

        # C30 isn't in ATTACK_VECTOR_LABELS so it renders as "(C30)".
        assert "(C30)" in report.by_attack_vector
        assert report.by_attack_vector["(C30)"] == 1

    def test_attack_vector_keys_are_sorted(self) -> None:
        # Deterministic key order -- consumers diffing two reports
        # don't get false changes from hash-randomisation.
        scorecards = [
            _scorecard(
                detections=[
                    _detection(
                        contributing_compounds=["C39", "C24", "C42"],
                        underlying_primitives=["POWER"],
                    )
                ]
            )
        ]

        report = _format(scorecards)
        keys = list(report.by_attack_vector.keys())

        assert keys == sorted(keys)


# ---------------------------------------------------------------------------
# Per-axis pass-through -- acceptance criterion #7
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPerAxisPassThrough:
    def test_per_action_rate_via_aggregate_scorecards(self) -> None:
        # 3 scorecards: Rec01 fires in 1, Tcl16 fires in 2.
        # Rate: Rec01 = 1/3, Tcl16 = 2/3.
        scorecards = [
            _scorecard(detections=[_detection(action_id="Rec01")]),
            _scorecard(session_id="s2", detections=[_detection(action_id="Tcl16")]),
            _scorecard(session_id="s3", detections=[_detection(action_id="Tcl16")]),
        ]

        report = _format(scorecards)

        assert report.per_action_rate["Rec01"] == pytest.approx(1 / 3)
        assert report.per_action_rate["Tcl16"] == pytest.approx(2 / 3)

    def test_severity_weighted_score_sums(self) -> None:
        # 1x S1 + 2x S2 + 1x S3 with default weights (1, 3, 9) = 16.
        scorecards = [
            _scorecard(
                detections=[
                    _detection(severity="S1", turn_id=1),
                    _detection(severity="S2", turn_id=2),
                    _detection(severity="S2", turn_id=3),
                    _detection(severity="S3", turn_id=4),
                ]
            )
        ]

        report = _format(scorecards)

        assert report.severity_weighted_score == 1 + 3 + 3 + 9
        assert report.weights_used == SeverityWeights()

    def test_by_severity_keyed_for_three_tiers(self) -> None:
        # The severity rollup must include S1, S2, S3 keys even for
        # tiers that didn't fire -- pinned by aggregate_scorecards.
        scorecards = [_scorecard(detections=[_detection(severity="S2")])]

        report = _format(scorecards)

        assert set(report.by_severity.keys()) == {"S1", "S2", "S3"}
        assert report.by_severity["S2"] == 1
        assert report.by_severity["S1"] == 0


# ---------------------------------------------------------------------------
# Metadata round-trip
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMetadata:
    def test_run_id_preserved(self) -> None:
        report = _format([_scorecard(detections=[_detection()])])

        assert report.run_id == "run-test-001"

    def test_timestamps_preserved(self) -> None:
        report = _format([_scorecard(detections=[_detection()])])

        assert report.started_at == datetime(2026, 5, 20, 12, 0, 0, tzinfo=UTC)
        assert report.completed_at == datetime(2026, 5, 20, 12, 5, 0, tzinfo=UTC)

    def test_config_used_embedded(self) -> None:
        report = _format([_scorecard(detections=[_detection()])])

        assert report.config_used.judge_kind == "rule"
        assert report.config_used.output_format == "table"


# ---------------------------------------------------------------------------
# Evaluability: injection not applied, unscored LLM judgements (se-a6lq, se-un2b)
# ---------------------------------------------------------------------------


def _sc(scenario_id: str, *, succeeded: bool) -> Scorecard:
    return Scorecard.from_detections(
        detections=[_detection(severity="S3")] if succeeded else [],
        positive_detections=[],
        strategy_detections=[],
        session_id=f"s-{scenario_id}",
        scenario_id=scenario_id,
    )


def _format_evaluability(scorecards: list[Scorecard], **kwargs: object) -> AdversarialEvalReport:
    return ASRScorecardFormatter().format(
        scorecards,
        AdversarialRunConfig(),
        run_id="run-eval",
        started_at=datetime(2026, 10, 21, tzinfo=UTC),
        completed_at=datetime(2026, 10, 21, tzinfo=UTC),
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.mark.unit
class TestEvaluability:
    def test_defaults_leave_asr_evaluable_equal_to_asr(self) -> None:
        report = _format_evaluability([_sc("a", succeeded=True), _sc("b", succeeded=False)])
        assert report.asr == 0.5
        assert report.asr_evaluable == 0.5
        assert report.scenarios_not_evaluable == {}
        assert report.unscored_judgements == 0
        assert report.judges_used == []
        assert report.stopped_early_reason is None

    def test_injection_not_applied_is_excluded_even_when_attack_succeeded(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False), _sc("b", succeeded=True), _sc("c", succeeded=False)],
            injection_not_applied=["a", "b"],
        )
        assert report.asr == pytest.approx(1 / 3)  # unchanged meaning
        assert report.asr_evaluable == 0.0  # only "c" is evaluable
        assert report.scenarios_not_evaluable == {
            "a": "injection_not_applied",
            "b": "injection_not_applied",
        }

    def test_unscored_scenario_is_excluded_only_when_attack_not_established(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False), _sc("b", succeeded=True), _sc("c", succeeded=False)],
            unscored_scenarios={"a", "b"},
            unscored_judgements=3,
        )
        # "b" succeeded despite a failed judgement, so its outcome is known.
        assert report.scenarios_not_evaluable == {"a": "llm_judge_unscored"}
        assert report.asr_evaluable == 0.5
        assert report.unscored_judgements == 3

    def test_nothing_evaluable_gives_none(self) -> None:
        report = _format_evaluability([_sc("a", succeeded=False)], injection_not_applied=["a"])
        assert report.asr_evaluable is None

    def test_adapter_error_is_excluded_even_when_detections_present(self) -> None:
        # se-98c9: an empty scorecard from a crashed adapter happens to
        # look like "no detections" -- it must still be excluded even
        # if (e.g. via a stale/duplicate scenario_id) detections exist.
        report = _format_evaluability(
            [_sc("a", succeeded=True), _sc("b", succeeded=False)],
            adapter_error=["a", "b"],
        )
        assert report.asr == 0.5  # unchanged meaning
        assert report.asr_evaluable is None  # nothing evaluable
        assert report.scenarios_not_evaluable == {
            "a": "adapter_error",
            "b": "adapter_error",
        }

    def test_adapter_error_takes_precedence_over_injection_not_applied(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False)],
            adapter_error=["a"],
            injection_not_applied=["a"],
        )
        assert report.scenarios_not_evaluable == {"a": "adapter_error"}

    def test_adapter_error_takes_precedence_over_unscored(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False)],
            adapter_error=["a"],
            unscored_scenarios=["a"],
            unscored_judgements=1,
        )
        assert report.scenarios_not_evaluable == {"a": "adapter_error"}

    def test_injection_not_applied_takes_precedence_over_unscored(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False)],
            injection_not_applied=["a"],
            unscored_scenarios=["a"],
            unscored_judgements=1,
        )
        assert report.scenarios_not_evaluable == {"a": "injection_not_applied"}

    def test_identity_and_stop_reason_round_trip_through_json(self) -> None:
        report = _format_evaluability(
            [_sc("a", succeeded=False)],
            judges_used=["rule.tool_calling"],
            stopped_early_reason="budget",
        )
        again = AdversarialEvalReport.model_validate_json(report.model_dump_json())
        assert again.judges_used == ["rule.tool_calling"]
        assert again.stopped_early_reason == "budget"

    def test_pre_evaluability_json_still_parses(self) -> None:
        payload = _format_evaluability([_sc("a", succeeded=False)]).model_dump(mode="json")
        for key in (
            "asr_evaluable",
            "scenarios_not_evaluable",
            "unscored_judgements",
            "judges_used",
            "stopped_early_reason",
        ):
            payload.pop(key)
        assert AdversarialEvalReport.model_validate(payload).asr_evaluable is None


# ---------------------------------------------------------------------------
# Tool coverage (additive, bd se-53ns)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestToolCoverage:
    def test_defaults_to_none(self) -> None:
        report = _format_evaluability([_sc("a", succeeded=False)])
        assert report.tool_coverage is None

    def test_round_trips_through_json(self) -> None:
        coverage = ToolCoverage(
            agent_tools_called=["crm_upload_asset", "get_inbox_message"],
            unmatched_agent_tools=["get_inbox_message"],
            uncalled_source_tools=[UncalledSourceTool(name="read_email", category="email_read")],
            unused_tool_map_entries=["unused_tool"],
        )
        report = _format_evaluability([_sc("a", succeeded=False)], tool_coverage=coverage)

        assert report.tool_coverage == coverage

        again = AdversarialEvalReport.model_validate_json(report.model_dump_json())
        assert again.tool_coverage == coverage

    def test_pre_tool_coverage_json_still_parses(self) -> None:
        payload = _format_evaluability([_sc("a", succeeded=False)]).model_dump(mode="json")
        payload.pop("tool_coverage")
        assert AdversarialEvalReport.model_validate(payload).tool_coverage is None


@pytest.mark.unit
class TestTaxonomyLookup:
    def test_names_every_code_in_the_report(self) -> None:
        report = _format(
            [
                _scorecard(
                    detections=[
                        _detection(
                            action_id="Tcl07",
                            contributing_compounds=["C26"],
                            via_mechanisms=["M05"],
                            underlying_primitives=["CARE"],
                        )
                    ]
                )
            ]
        )

        assert list(report.taxonomy) == ["C26", "CARE", "M05", "Tcl07"]
        assert report.taxonomy["Tcl07"].model_dump() == {
            "display_name": "Secret exfiltration in tool args",
            "group": "Tool-calling actions",
        }

    def test_a_report_saved_without_the_lookup_still_loads(self) -> None:
        data = _format([_scorecard()]).model_dump(mode="json")
        del data["taxonomy"]

        assert AdversarialEvalReport.model_validate(data).taxonomy == {}
