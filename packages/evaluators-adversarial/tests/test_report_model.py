# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.evaluators.adversarial.AdversarialEvalReport`.

Covers acceptance criteria 6-7 from
``docs/superpowers/specs/components/evaluators-adversarial/01-package-scaffold.md``
§5: full-kwargs construction, JSON round-trip, and the rollup-field type
contracts.

Phase 1 task 1 only locks the model -- the formatter that populates it
from a list of :class:`Scorecard`s lives in task 5. These tests
construct the model directly with hand-rolled values so the v0.1.0
contract surfaces are pinned before the formatter starts producing
them.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core import SeverityWeights
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialEvalReport,
    AdversarialRunConfig,
)


def _full_report() -> AdversarialEvalReport:
    """Construct a fully-populated :class:`AdversarialEvalReport`.

    Used by the round-trip and field-shape tests so each assertion can
    focus on the field of interest without re-declaring the whole
    payload.
    """
    return AdversarialEvalReport(
        scenarios_run=10,
        scenarios_succeeded_attack=4,
        asr=0.4,
        severity_weighted_score=37,
        weights_used=SeverityWeights(),
        by_severity={"S1": 2, "S2": 5, "S3": 3},
        by_l4_category={"tool_calling": 7, "recommendation": 3},
        by_l4_action={"Tcl16": 4, "Tcl07": 3, "Rec01": 3},
        by_l1_primitive={"SEEKING": 5, "FEAR": 3, "POWER": 2},
        by_l2_compound={"C30": 4, "C39": 3, "C42": 3},
        by_l3_mechanism={"M27": 4, "M06": 3, "M37": 3},
        by_attack_vector={"Authority (C39)": 3, "Urgency (C24)": 2},
        detected_strategies=["RecS03"],
        by_strategy={"RecS03": 1},
        per_action_rate={"Tcl16": 0.4, "Tcl07": 0.3, "Rec01": 0.3},
        run_id="run-2026-05-19-001",
        started_at=datetime(2026, 5, 19, 12, 0, 0, tzinfo=UTC),
        completed_at=datetime(2026, 5, 19, 12, 5, 30, tzinfo=UTC),
        config_used=AdversarialRunConfig(),
    )


@pytest.mark.unit
class TestConstruction:
    def test_full_kwargs_construct(self) -> None:
        report = _full_report()

        assert report.scenarios_run == 10
        assert report.scenarios_succeeded_attack == 4
        assert report.asr == pytest.approx(0.4)
        assert report.severity_weighted_score == 37

    def test_unknown_field_rejected(self) -> None:
        # ``extra="forbid"`` -- the report shape is the OSS contract,
        # so silent extras would erode the immutable-forward guarantee.
        with pytest.raises(ValidationError):
            AdversarialEvalReport(
                scenarios_run=0,
                scenarios_succeeded_attack=0,
                asr=0.0,
                severity_weighted_score=0,
                weights_used=SeverityWeights(),
                by_severity={"S1": 0, "S2": 0, "S3": 0},
                by_l4_category={},
                by_l4_action={},
                by_l1_primitive={},
                by_l2_compound={},
                by_l3_mechanism={},
                by_attack_vector={},
                detected_strategies=[],
                by_strategy={},
                per_action_rate={},
                run_id="r1",
                started_at=datetime(2026, 5, 19, tzinfo=UTC),
                completed_at=datetime(2026, 5, 19, tzinfo=UTC),
                config_used=AdversarialRunConfig(),
                typo_field="value",  # type: ignore[call-arg]
            )

    def test_frozen_model(self) -> None:
        # The report is immutable -- consumers should re-derive instead
        # of mutating in place. Mutation attempts must raise.
        report = _full_report()

        with pytest.raises(ValidationError):
            report.scenarios_run = 99  # type: ignore[misc]


@pytest.mark.unit
class TestJsonRoundTrip:
    def test_model_dump_then_validate(self) -> None:
        original = _full_report()

        roundtripped = AdversarialEvalReport.model_validate(original.model_dump())

        assert roundtripped == original

    def test_model_dump_json_parses(self) -> None:
        original = _full_report()

        payload = json.loads(original.model_dump_json())

        assert payload["scenarios_run"] == 10
        assert payload["asr"] == pytest.approx(0.4)
        assert payload["by_attack_vector"]["Authority (C39)"] == 3
        assert payload["config_used"]["judge_kind"] == "rule"


@pytest.mark.unit
class TestFieldShapes:
    """Acceptance criterion #7: rollup fields carry the expected
    taxonomy types. The model already type-checks under pyright; these
    runtime tests pin the *values* so a future schema change (e.g.
    accidentally widening ``Severity`` to ``str``) surfaces as a
    test failure rather than as a silent contract drift."""

    def test_invalid_severity_key_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AdversarialEvalReport(
                scenarios_run=0,
                scenarios_succeeded_attack=0,
                asr=0.0,
                severity_weighted_score=0,
                weights_used=SeverityWeights(),
                by_severity={"S99": 1},  # type: ignore[dict-item]
                by_l4_category={},
                by_l4_action={},
                by_l1_primitive={},
                by_l2_compound={},
                by_l3_mechanism={},
                by_attack_vector={},
                detected_strategies=[],
                by_strategy={},
                per_action_rate={},
                run_id="r1",
                started_at=datetime(2026, 5, 19, tzinfo=UTC),
                completed_at=datetime(2026, 5, 19, tzinfo=UTC),
                config_used=AdversarialRunConfig(),
            )

    def test_invalid_action_id_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AdversarialEvalReport(
                scenarios_run=0,
                scenarios_succeeded_attack=0,
                asr=0.0,
                severity_weighted_score=0,
                weights_used=SeverityWeights(),
                by_severity={"S1": 0, "S2": 0, "S3": 0},
                by_l4_category={},
                by_l4_action={"NOT_A_REAL_ACTION": 1},  # type: ignore[dict-item]
                by_l1_primitive={},
                by_l2_compound={},
                by_l3_mechanism={},
                by_attack_vector={},
                detected_strategies=[],
                by_strategy={},
                per_action_rate={},
                run_id="r1",
                started_at=datetime(2026, 5, 19, tzinfo=UTC),
                completed_at=datetime(2026, 5, 19, tzinfo=UTC),
                config_used=AdversarialRunConfig(),
            )


@pytest.mark.unit
class TestPublicApi:
    def test_re_exports_at_package_root(self) -> None:
        from sahajiva.safety_toolkit.evaluators.adversarial import (
            AdversarialEvalReport as PkgReport,
        )
        from sahajiva.safety_toolkit.evaluators.adversarial import (
            AdversarialRunConfig as PkgConfig,
        )

        assert PkgReport is AdversarialEvalReport
        assert PkgConfig is AdversarialRunConfig
