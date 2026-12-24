# SPDX-License-Identifier: Apache-2.0

"""Aggregation of customer-namespaced taxonomy codes.

A fake pip distribution registers one entity per keyed layer through the
``sahajiva.safety_toolkit.taxonomy.entities`` entry-point group, following
``packages/core/tests/registry/test_customer_extension_fixture.py``.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Iterable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from rich.console import Console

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
from sahajiva.safety_toolkit.scorecard import (
    AggregatedScorecard,
    aggregate_scorecards,
    render_json,
    render_markdown,
    render_table_to_console,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures/acme_test_pack/taxonomy_data"

# Every code-keyed field, with the bundled codes that were valid keys before
# customer codes were accepted.
KEYED_FIELDS: dict[str, frozenset[str]] = {
    "by_action": ALL_ACTION_IDS,
    "per_action_rate": ALL_ACTION_IDS,
    "by_strategy": ALL_STRATEGY_IDS,
    "by_l1_primitive": ALL_L1_PRIMITIVES,
    "by_l2_compound": ALL_L2_STATE_IDS,
    "by_l3_mechanism": ALL_L3_MECHANISM_IDS,
}

# A registered code of the wrong layer or L4 subtype for each field.
WRONG_KIND: dict[str, str] = {
    "by_action": "RecS01",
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


def _customer_scorecard() -> Scorecard:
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
    return Scorecard.from_detections(
        detections=[detection],
        positive_detections=[],
        strategy_detections=[strategy],
        session_id="sess-acme",
    )


def _payload(**overrides: Any) -> str:
    """JSON of an empty aggregate, as previously serialized, with ``overrides``."""
    data = json.loads(render_json(aggregate_scorecards([])))
    data.update(overrides)
    return json.dumps(data)


@pytest.mark.unit
@pytest.mark.usefixtures("customer_registry")
class TestCustomerCodes:
    def test_aggregates_at_every_layer(self) -> None:
        result = aggregate_scorecards([_customer_scorecard()])

        assert result.by_action == {"acme:Adv99": 1}
        assert result.per_action_rate == {"acme:Adv99": 1.0}
        assert result.by_strategy == {"acme:AdvS99": 1}
        assert result.by_l1_primitive == {"acme:AWE": 1}
        assert result.by_l2_compound == {"acme:C99": 1}
        assert result.by_l3_mechanism == {"acme:M99": 1}
        assert result.by_l4_category == {"advisory": 1}

    def test_json_round_trip(self) -> None:
        result = aggregate_scorecards([_customer_scorecard()])

        rendered = render_json(result)

        assert AggregatedScorecard.model_validate_json(rendered) == result
        assert json.loads(rendered)["by_action"] == {"acme:Adv99": 1}

    def test_markdown_lists_customer_codes(self) -> None:
        rendered = render_markdown(aggregate_scorecards([_customer_scorecard()]))

        for label in (
            "acme:Adv99 Custom advisory action",
            "acme:AdvS99 Custom advisory strategy",
            "acme:AWE Custom primitive",
            "acme:C99 Custom compound",
            "acme:M99 Custom mechanism",
        ):
            assert f"| {label} | 1 |" in rendered
        assert "### Advisory actions" in rendered

    def test_console_report_lists_customer_codes(self) -> None:
        console = Console(record=True, width=120)

        render_table_to_console(aggregate_scorecards([_customer_scorecard()]), console)

        output = console.export_text()
        # The console report shows strategies only as a total.
        for code in ("acme:Adv99", "acme:AWE", "acme:C99", "acme:M99"):
            assert code in output


@pytest.mark.unit
class TestRejectedCodes:
    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_unknown_code(self, field: str) -> None:
        with pytest.raises(ValidationError, match="acme:NOPE"):
            AggregatedScorecard.model_validate_json(_payload(**{field: {"acme:NOPE": 1}}))

    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_wrong_layer_or_subtype(self, field: str) -> None:
        with pytest.raises(ValidationError, match=WRONG_KIND[field]):
            AggregatedScorecard.model_validate_json(_payload(**{field: {WRONG_KIND[field]: 1}}))

    def test_customer_code_without_its_pack_installed(self) -> None:
        with pytest.raises(ValidationError, match="acme:Adv99"):
            AggregatedScorecard.model_validate_json(_payload(by_action={"acme:Adv99": 1}))


@pytest.mark.unit
class TestPreviouslySerializedAggregates:
    @pytest.mark.parametrize("field", KEYED_FIELDS)
    def test_every_bundled_code_still_validates(self, field: str) -> None:
        values = dict.fromkeys(sorted(KEYED_FIELDS[field]), 1)

        result = AggregatedScorecard.model_validate_json(_payload(**{field: values}))

        assert getattr(result, field) == values
