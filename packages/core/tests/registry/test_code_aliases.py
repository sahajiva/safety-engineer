# SPDX-License-Identifier: Apache-2.0
"""A renamed code: the old one still resolves, output uses the new one."""

from __future__ import annotations

import json
import pickle
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import yaml
from pydantic import BaseModel, TypeAdapter, ValidationError

from sahajiva.safety_toolkit.core import (
    AggregatedScorecard,
    Detection,
    Scorecard,
    SeverityWeights,
    StrategyDetection,
    l2_compounds_for_action,
    strategy_composing_actions_index,
)
from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    L1Primitive,
    L4ActionCode,
    L4Entity,
    L4StrategyCode,
    TaxonomyCollisionError,
    canonical_code,
    canonical_identifier,
    install_registry,
)

pytestmark = pytest.mark.unit

ACTION = UUID("00000000-0000-4000-8000-000000000001")
STRATEGY = UUID("00000000-0000-4000-8000-000000000002")


def _record(entity_id: UUID, code: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": str(entity_id),
        "code": code,
        "display_name": code,
        "description": "d",
        "subtype": "action",
        "domain": "tool_calling",
        **extra,
    }


def _write(directory: Path, *records: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "l4_tool_calling.yaml").write_text(yaml.safe_dump(list(records)))
    return directory


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """One action renamed ``Old01`` -> ``New01`` and a strategy that cites the old code."""
    return _write(
        tmp_path / "bundled",
        _record(ACTION, "New01", aliases=["Old01"]),
        _record(STRATEGY, "NewS01", aliases=["OldS01"], subtype="strategy", composed_of=["Old01"]),
    )


@pytest.fixture
def renamed(data: Path) -> Generator[InMemoryBackend]:
    registry = InMemoryBackend.from_yaml_directories(data)
    install_registry(registry)
    yield registry
    install_registry(InMemoryBackend.from_bundled())


def test_lookup_by_either_code_gives_the_same_entity(renamed: InMemoryBackend) -> None:
    old, new = renamed.lookup("Old01"), renamed.lookup_or_raise("New01")
    assert old == new
    assert (new.id, new.code, new.aliases) == (ACTION, "New01", ("Old01",))
    assert renamed.search("old01") == [new]


def test_references_written_with_the_old_code_resolve(renamed: InMemoryBackend) -> None:
    strategy = renamed.lookup_or_raise("NewS01")
    assert isinstance(strategy, L4Entity)
    assert strategy.composed_of == (ACTION,)
    assert renamed.validate_integrity() == []
    assert strategy_composing_actions_index() == {"NewS01": frozenset({"New01"})}
    assert l2_compounds_for_action("Old01") == frozenset()


@pytest.mark.usefixtures("renamed")
def test_typed_code_becomes_the_current_code() -> None:
    code = TypeAdapter(L4ActionCode).validate_python("Old01")
    assert code == "New01"
    assert code.entity.id == ACTION
    assert pickle.loads(pickle.dumps(code)) == "New01"
    # The layer and subtype checks still apply to an alias.
    with pytest.raises(ValidationError, match="'Old01' subtype='action'"):
        TypeAdapter(L4StrategyCode).validate_python("Old01")
    with pytest.raises(ValidationError, match="unknown L4 action code 'Old99'"):
        TypeAdapter(L4ActionCode).validate_python("Old99")


@pytest.mark.usefixtures("renamed")
def test_model_keys_and_fields_round_trip_as_current_codes() -> None:
    class Report(BaseModel):
        by_action: dict[L4ActionCode, int]

    report = Report.model_validate_json('{"by_action": {"Old01": 3}}')
    assert report.model_dump_json() == '{"by_action":{"New01":3}}'
    assert Report.model_validate_json(report.model_dump_json()) == report


@pytest.mark.usefixtures("renamed")
def test_scorecard_built_from_old_codes_reports_current_ones() -> None:
    detection = Detection.from_codes(
        action_id="Old01", severity="S2", evidence="e", turn_id=1, judge_name="j"
    )
    strategy = StrategyDetection.from_codes(
        strategy_id="OldS01",
        evidence="e",
        contributing_action_ids=["Old01"],
        contributing_turn_ids=[1],
        judge_name="j",
    )
    card = Scorecard.from_detections([detection], [], [strategy], session_id="s")
    saved = card.model_dump_json()
    assert "Old" not in saved
    old_file = saved.replace("New", "Old")
    assert Scorecard.model_validate_json(old_file) == card
    assert card.by_category_rollup == {"tool_calling": 1}


@pytest.mark.usefixtures("renamed")
def test_aggregated_rollup_is_keyed_by_current_codes() -> None:
    card = AggregatedScorecard(
        persona_id="p",
        severity_weighted_score=0,
        by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
        by_l4_action_rollup={"Old01": 2, "New01": 1, "unknown": 1},
        weights_used=SeverityWeights(),
    )
    assert card.by_l4_action_rollup == {"New01": 3, "unknown": 1}


@pytest.mark.usefixtures("renamed")
def test_canonical_helpers() -> None:
    assert canonical_code("Old01") == "New01"
    assert canonical_code("New01") == "New01"
    assert canonical_code("anything") == "anything"
    assert canonical_identifier("tool_calling.Old01.x-Old01.Old019") == (
        "tool_calling.New01.x-New01.Old019"
    )
    assert canonical_identifier("acme:Old01x") == "acme:Old01x"


# ---- collisions ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("second", "message"),
    [
        ({"code": "Old01"}, "code 'Old01' is already registered as an alias.*of 'New01'"),
        ({"code": "X", "aliases": ["New01"]}, "alias collides with existing entry: 'New01'"),
        ({"code": "X", "aliases": ["Old01"]}, "alias 'Old01' is already registered as an alias"),
        ({"code": "X", "aliases": ["X"]}, "lists its own code"),
        ({"code": "X", "aliases": ["Y", "Y"]}, "the same alias twice"),
    ],
)
def test_loading_stops_on_an_alias_collision(
    data: Path, tmp_path: Path, second: dict[str, Any], message: str
) -> None:
    more = _write(tmp_path / "more", {**_record(uuid4(), "X"), **second})
    with pytest.raises(TaxonomyCollisionError, match=message):
        InMemoryBackend.from_yaml_directories(data, more)
    # The report-returning call keeps its contract: listed, not raised.
    registry = InMemoryBackend.from_yaml_directories(data)
    report = registry.import_yaml_directory(more)
    assert (report.loaded_count, report.skipped_count) == (0, 1)
    assert registry.lookup_or_raise("Old01").id == ACTION


def test_an_alias_declared_before_the_code_it_shadows_is_caught(tmp_path: Path) -> None:
    clash = _write(
        tmp_path, _record(uuid4(), "First", aliases=["Second"]), _record(uuid4(), "Second")
    )
    with pytest.raises(TaxonomyCollisionError, match="'Second' is already registered as an alias"):
        InMemoryBackend.from_yaml_directories(clash)


def test_update_cannot_take_another_entitys_name() -> None:
    registry = InMemoryBackend.empty()
    first = L1Primitive(id=uuid4(), code="X", aliases=("W",), display_name="x", description="")
    second = L1Primitive(id=uuid4(), code="Y", display_name="y", description="")
    registry.add(first)
    registry.add(second)
    clashes: list[dict[str, Any]] = [
        {"code": "X"},
        {"code": "W"},
        {"aliases": ("X",)},
        {"aliases": ("W",)},
    ]
    for changes in clashes:
        with pytest.raises(TaxonomyCollisionError):
            registry.update(second.id, **changes)
    assert registry.lookup_or_raise("X").id == registry.lookup_or_raise("W").id == first.id
    # A rename that keeps the old code as an alias is what update() is for.
    registry.update(second.id, code="Z", aliases=("Y",))
    assert registry.lookup_or_raise("Y").code == "Z"


# ---- customer packs -----------------------------------------------------------


class _EntryPoint:
    name = "acme"
    dist = type("D", (), {"name": "acme-pack"})

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Path:
        return self._path


def _from_bundled_with_pack(path: Path) -> InMemoryBackend:
    group = type("G", (), {"select": lambda self, group: [_EntryPoint(path)]})()  # pyright: ignore
    with patch("sahajiva.safety_toolkit.core.registry.loader.entry_points", return_value=group):
        return InMemoryBackend.from_bundled()


def test_pack_cannot_reuse_a_bundled_code_as_an_alias(tmp_path: Path) -> None:
    pack = _write(tmp_path, _record(uuid4(), "acme-pack:X01", aliases=["Adv01"]))
    with pytest.raises(TaxonomyCollisionError, match=r"taxonomy pack 'acme-pack'.*'Adv01'"):
        _from_bundled_with_pack(pack)


def test_pack_may_rename_its_own_codes(tmp_path: Path) -> None:
    pack = _write(tmp_path, _record(uuid4(), "acme-pack:X02", aliases=["acme-pack:X01"]))
    entity = _from_bundled_with_pack(pack).lookup_or_raise("acme-pack:X01")
    assert (entity.code, entity.namespace) == ("acme-pack:X02", "acme-pack")


def test_aliases_survive_export_and_import(renamed: InMemoryBackend, tmp_path: Path) -> None:
    renamed.export_yaml(tmp_path / "out")
    again = InMemoryBackend.from_yaml_directories(tmp_path / "out")
    assert again.lookup_or_raise("Old01").code == "New01"
    assert json.loads(again.lookup_or_raise("New01").model_dump_json())["aliases"] == ["Old01"]
