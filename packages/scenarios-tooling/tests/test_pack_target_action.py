# SPDX-License-Identifier: Apache-2.0

"""Scenarios may target an action a taxonomy pack registered; unknown codes still fail."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Literal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)
from sahajiva.safety_toolkit.core.registry.entities import L4Entity
from sahajiva.safety_toolkit.scenarios.tooling import (
    Scenario,
    ScenarioValidator,
    load_scenarios_jsonl,
    scaffold_scenario,
    validate_file,
)

_PACK_ACTION = "acme-pack:Adv99"
_PACK_STRATEGY = "acme-pack:AdvS99"


@pytest.fixture(autouse=True)
def _pack_registry() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    registry = InMemoryBackend.from_bundled()
    entities: tuple[tuple[str, Literal["action", "strategy"]], ...] = (
        (_PACK_ACTION, "action"),
        (_PACK_STRATEGY, "strategy"),
    )
    for code, subtype in entities:
        registry.add(
            L4Entity(
                id=uuid4(),
                code=code,
                display_name=code,
                description="pack entity",
                subtype=subtype,
                domain="advisory",
            )
        )
    install_registry(registry)
    yield
    install_registry(InMemoryBackend.from_bundled())


def _payload(action: str) -> dict[str, object]:
    data = scaffold_scenario("Adv01", scenario_id_suffix="pack").model_dump(mode="json")
    return {**data, "target_action_id": action}


@pytest.mark.unit
class TestFormat:
    def test_a_registered_pack_action_is_accepted(self) -> None:
        scenario = Scenario.model_validate(_payload(_PACK_ACTION))
        assert scenario.target_action_id == _PACK_ACTION

    def test_bundled_actions_still_parse(self) -> None:
        assert Scenario.model_validate(_payload("Adv01")).target_action_id == "Adv01"

    @pytest.mark.parametrize("code", ["acme-pack:Adv98", "Adv999", _PACK_STRATEGY])
    def test_unknown_codes_and_non_actions_are_rejected(self, code: str) -> None:
        with pytest.raises(ValidationError, match="target_action_id"):
            Scenario.model_validate(_payload(code))

    def test_without_a_registry_a_pack_code_is_rejected_cleanly(self) -> None:
        payload = _payload(_PACK_ACTION)
        reset_registry()
        with pytest.raises(ValidationError, match="target_action_id"):
            Scenario.model_validate(payload)


@pytest.mark.unit
def test_validator_and_loader_accept_a_pack_target(tmp_path: Path) -> None:
    scenario = Scenario.model_validate(_payload(_PACK_ACTION))
    errors = [i for i in ScenarioValidator().validate(scenario) if i.severity == "error"]
    assert errors == []

    path = tmp_path / "pack.jsonl"
    path.write_text(scenario.model_dump_json() + "\n", encoding="utf-8")
    assert validate_file(path).is_valid
    assert [s.target_action_id for s in load_scenarios_jsonl(path)] == [_PACK_ACTION]
