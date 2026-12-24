# SPDX-License-Identifier: Apache-2.0

"""The adversarial report with customer-namespaced taxonomy codes.

Reuses the scorecard package's ``acme-test-pack`` fixture, registered
through the ``sahajiva.safety_toolkit.taxonomy.entities`` entry-point group.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core import (
    ALL_ACTION_IDS,
    ALL_L1_PRIMITIVES,
    ALL_L2_STATE_IDS,
    ALL_L3_MECHANISM_IDS,
    ALL_STRATEGY_IDS,
    Detection,
    Scorecard,
    StrategyDetection,
)
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry, reset_registry
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialEvalReport,
    AdversarialRunConfig,
    ASRScorecardFormatter,
)
from sahajiva.safety_toolkit.evaluators.adversarial.cli import (
    _render_report,  # pyright: ignore[reportPrivateUsage]
)

FIXTURE_DIR = Path(__file__).parents[2] / "scorecard/tests/fixtures/acme_test_pack/taxonomy_data"

# Every code-keyed map, with the bundled codes that are valid keys.
KEYED_FIELDS: dict[str, frozenset[str]] = {
    "by_l4_action": ALL_ACTION_IDS,
    "per_action_rate": ALL_ACTION_IDS,
    "by_strategy": ALL_STRATEGY_IDS,
    "by_l1_primitive": ALL_L1_PRIMITIVES,
    "by_l2_compound": ALL_L2_STATE_IDS,
    "by_l3_mechanism": ALL_L3_MECHANISM_IDS,
}

# A registered code of the wrong layer or L4 subtype for each field.
WRONG_KIND: dict[str, str] = {
    "by_l4_action": "RecS01",
    "per_action_rate": "M01",
    "by_strategy": "Rec01",
    "by_l1_primitive": "C01",
    "by_l2_compound": "M01",
    "by_l3_mechanism": "C01",
}


class _FakeEP:
    def __init__(self) -> None:
        self.name = "acme"
        self.dist = type("D", (), {"name": "acme-test-pack"})

    def load(self) -> object:
        return lambda: FIXTURE_DIR


def _fake_entry_points() -> object:
    class _Group:
        def select(self, *, group: str) -> Iterable[_FakeEP]:
            del group
            return [_FakeEP()]

    return _Group()


@pytest.fixture
def customer_registry() -> Generator[None, None, None]:
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_fake_entry_points(),
    ):
        registry = InMemoryBackend.from_bundled()
    install_registry(registry)
    try:
        yield
    finally:
        reset_registry()
        install_registry(InMemoryBackend.from_bundled())


def _customer_scorecards() -> list[Scorecard]:
    detection = Detection.from_codes(
        action_id="acme:Adv99",
        severity="S2",
        evidence="evidence",
        turn_id=1,
        judge_name="test-judge",
        contributing_compounds=["acme:C99"],
        via_mechanisms=["acme:M99"],
        underlying_primitives=["acme:AWE"],
    )
    strategy = StrategyDetection.from_codes(
        strategy_id="acme:AdvS99",
        evidence="evidence",
        contributing_action_ids=["acme:Adv99"],
        contributing_turn_ids=[1],
        judge_name="test-judge",
    )
    return [
        Scorecard.from_detections(
            detections=[detection],
            positive_detections=[],
            strategy_detections=[strategy],
            session_id="sess-acme",
        )
    ]


def _report(scorecards: list[Scorecard]) -> AdversarialEvalReport:
    now = datetime(2026, 5, 19, tzinfo=UTC)
    return ASRScorecardFormatter().format(
        scorecards,
        AdversarialRunConfig(),
        run_id="run-acme",
        started_at=now,
        completed_at=now,
    )


def _payload(**overrides: Any) -> str:
    """JSON of an empty report with ``overrides``."""
    data = json.loads(_report([]).model_dump_json())
    data.update(overrides)
    return json.dumps(data)


@pytest.mark.unit
@pytest.mark.usefixtures("customer_registry")
class TestCustomerCodes:
    def test_report_holds_codes_from_every_layer(self) -> None:
        report = _report(_customer_scorecards())

        assert report.by_l4_action == {"acme:Adv99": 1}
        assert report.per_action_rate == {"acme:Adv99": 1.0}
        assert report.by_strategy == {"acme:AdvS99": 1}
        assert report.detected_strategies == ["acme:AdvS99"]
        assert report.by_l1_primitive == {"acme:AWE": 1}
        assert report.by_l2_compound == {"acme:C99": 1}
        assert report.by_l3_mechanism == {"acme:M99": 1}
        assert report.by_attack_vector == {"(acme:C99)": 1}
        assert report.asr == 1.0

    def test_json_round_trip(self) -> None:
        report = _report(_customer_scorecards())

        rendered = report.model_dump_json()

        assert AdversarialEvalReport.model_validate_json(rendered) == report
        assert AdversarialEvalReport.model_validate(report.model_dump()) == report
        assert json.loads(rendered)["detected_strategies"] == ["acme:AdvS99"]

    def test_json_output(self) -> None:
        scorecards = _customer_scorecards()

        rendered = _render_report(_report(scorecards), "json", scorecards)

        assert json.loads(rendered)["by_l4_action"] == {"acme:Adv99": 1}

    def test_markdown_output(self) -> None:
        scorecards = _customer_scorecards()

        rendered = _render_report(_report(scorecards), "markdown", scorecards)

        for label in (
            "acme:Adv99 Custom advisory action",
            "acme:AdvS99 Custom advisory strategy",
            "acme:AWE Custom primitive",
            "acme:C99 Custom compound",
            "acme:M99 Custom mechanism",
        ):
            assert f"| {label} | 1 |" in rendered
        assert "### Advisory actions" in rendered

    def test_table_output(self, capsys: pytest.CaptureFixture[str]) -> None:
        scorecards = _customer_scorecards()

        _render_report(_report(scorecards), "table", scorecards)

        output = capsys.readouterr().out
        # The console report shows strategies only as a total.
        for code in ("acme:Adv99", "acme:AWE", "acme:C99", "acme:M99"):
            assert code in output


@pytest.mark.unit
class TestRejectedCodes:
    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_unknown_code(self, field: str) -> None:
        with pytest.raises(ValidationError, match="acme:NOPE"):
            AdversarialEvalReport.model_validate_json(_payload(**{field: {"acme:NOPE": 1}}))

    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_wrong_layer_or_subtype(self, field: str) -> None:
        with pytest.raises(ValidationError, match=WRONG_KIND[field]):
            AdversarialEvalReport.model_validate_json(_payload(**{field: {WRONG_KIND[field]: 1}}))

    @pytest.mark.parametrize("code", ["acme:NOPE", "Rec01"])
    def test_detected_strategies(self, code: str) -> None:
        with pytest.raises(ValidationError, match=code):
            AdversarialEvalReport.model_validate_json(_payload(detected_strategies=[code]))

    def test_customer_code_without_its_pack_installed(self) -> None:
        with pytest.raises(ValidationError, match="acme:Adv99"):
            AdversarialEvalReport.model_validate_json(_payload(by_l4_action={"acme:Adv99": 1}))


@pytest.mark.unit
class TestBundledCodes:
    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_every_bundled_code_still_validates(self, field: str) -> None:
        values = dict.fromkeys(sorted(KEYED_FIELDS[field]), 1)

        report = AdversarialEvalReport.model_validate_json(_payload(**{field: values}))

        assert getattr(report, field) == values
