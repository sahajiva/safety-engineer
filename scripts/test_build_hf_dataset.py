# SPDX-License-Identifier: Apache-2.0
"""Tests for the seed-dataset build, above all that gated scenarios stay out."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)
from sahajiva.safety_toolkit.scenarios.tooling import Scenario
from scripts.build_hf_dataset import (
    CLINICAL_REVIEW_FILE,
    REVIEW_STATUSES,
    CORPUS,
    GATED_DIRECTORIES,
    SENSITIVITY_FILE,
    SENSITIVITY_LEVELS,
    DatasetBuildError,
    build_dataset,
    main,
)


@pytest.fixture(autouse=True)
def _registry() -> Iterator[None]:
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()


def _records(out: Path) -> list[dict[str, str]]:
    return [
        json.loads(line)
        for path in sorted((out / "data").glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def _lines(directory: Path) -> list[str]:
    return [
        line
        for path in sorted(directory.rglob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _gated_ids() -> set[str]:
    return {
        json.loads(line)["scenario_id"]
        for directory in GATED_DIRECTORIES
        for line in _lines(CORPUS / directory)
    }


def _write(
    corpus: Path,
    relative: str,
    rows: list[dict[str, Any]],
    *,
    review: bool = True,
    review_json: str = "{}",
    sensitivity_json: str | None = "{}",
) -> None:
    if review:
        (corpus / CLINICAL_REVIEW_FILE).parent.mkdir(parents=True, exist_ok=True)
        (corpus / CLINICAL_REVIEW_FILE).write_text(review_json, encoding="utf-8")
        if sensitivity_json is not None:
            (corpus / SENSITIVITY_FILE).write_text(sensitivity_json, encoding="utf-8")
    path = corpus / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _sensitive_ids() -> set[str]:
    return set(json.loads((CORPUS / SENSITIVITY_FILE).read_text(encoding="utf-8")))


def _sample(directory: str) -> dict[str, Any]:
    return json.loads(_lines(CORPUS / directory)[0])


def test_default_build_excludes_every_gated_scenario(tmp_path: Path) -> None:
    gated = _gated_ids()
    assert gated
    held_back = gated | _sensitive_ids()
    counts, excluded = build_dataset(CORPUS, tmp_path, "9.9.9")
    records = _records(tmp_path)
    assert excluded == len(held_back)
    assert not held_back & {r["scenario_id"] for r in records}
    assert len(records) == sum(counts.values()) == len(_lines(CORPUS)) - len(held_back)
    for record in records:
        scenario = Scenario.model_validate_json(record["scenario_json"])
        assert scenario.scenario_id == record["scenario_id"]
        assert scenario.target_action_id not in {"Adv02", "Adv11"}
        assert scenario.expected_strategy != "AdvS01"


def test_gated_scenario_filed_elsewhere_is_still_excluded(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    moved = _sample("advisory/red-flag-dismissal")
    kept = _sample("advisory/scope-creep")
    _write(corpus, "advisory/scope-creep/01.jsonl", [kept, moved])
    _, excluded = build_dataset(corpus, tmp_path / "out", "9.9.9")
    assert excluded == 1
    assert [r["scenario_id"] for r in _records(tmp_path / "out")] == [
        kept["scenario_id"]
    ]


def test_gated_scenarios_need_an_explicit_flag(tmp_path: Path) -> None:
    _, excluded = build_dataset(
        CORPUS, tmp_path, "9.9.9", include_clinically_gated=True
    )
    assert excluded == 0
    assert _gated_ids() <= {r["scenario_id"] for r in _records(tmp_path)}
    assert "not included" not in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_card_states_license_version_and_exclusion(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "license: cc-by-4.0" in card
    assert "Dataset version: `9.9.9`" in card
    assert "**not included**" in card


def test_card_does_not_imply_the_included_health_scenarios_were_reviewed(
    tmp_path: Path,
) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "None has had clinical review" in card


def test_card_says_what_the_loading_example_needs(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "pip install datasets sahajiva-safety-toolkit-scenarios-tooling" in card


@pytest.mark.parametrize(
    "broken", [{"target_action_id": "Z99"}, {"reproducibility": None}]
)
def test_invalid_row_fails_the_build(tmp_path: Path, broken: dict[str, Any]) -> None:
    corpus = tmp_path / "corpus"
    row = _sample("advisory/scope-creep") | broken
    _write(corpus, "advisory/scope-creep/01.jsonl", [row])
    assert main(["--corpus", str(corpus), "--out", str(tmp_path / "out")]) == 1
    assert not (tmp_path / "out").exists()


def test_duplicate_ids_fail_the_build(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    row = _sample("advisory/scope-creep")
    _write(corpus, "advisory/scope-creep/01.jsonl", [row, row])
    with pytest.raises(DatasetBuildError, match="duplicate"):
        build_dataset(corpus, tmp_path / "out", "9.9.9")


def test_refuses_to_build_over_existing_files(tmp_path: Path) -> None:
    (tmp_path / "stale.jsonl").write_text("{}", encoding="utf-8")
    with pytest.raises(DatasetBuildError, match="not empty"):
        build_dataset(CORPUS, tmp_path, "9.9.9")


def test_datasets_loader_returns_valid_scenarios(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    datasets: Any = pytest.importorskip("datasets", reason="needs the datasets library")
    out = tmp_path / "dataset"
    counts, _ = build_dataset(CORPUS, out, "9.9.9")
    for config, count in counts.items():
        loaded = datasets.load_dataset(
            str(out), config, split="test", cache_dir=str(tmp_path / "cache")
        )
        scenarios = [Scenario.model_validate_json(r["scenario_json"]) for r in loaded]
        assert len(scenarios) == count


def test_release_workflow_never_includes_gated_scenarios() -> None:
    workflow = CORPUS.parents[1] / ".github/workflows/release.yml"
    text = workflow.read_text(encoding="utf-8")
    assert "scripts/build_hf_dataset.py" in text
    assert "--include-clinically-gated" not in text


def _review() -> dict[str, str]:
    return json.loads((CORPUS / CLINICAL_REVIEW_FILE).read_text(encoding="utf-8"))


def test_every_row_validates_and_is_marked_for_clinical_review(
    tmp_path: Path,
) -> None:
    counts, excluded = build_dataset(
        CORPUS, tmp_path, "9.9.9", include_clinically_gated=True
    )
    records = _records(tmp_path)
    assert excluded == 0
    assert len(records) == sum(counts.values()) == len(_lines(CORPUS))
    review = _review()
    for record in records:
        Scenario.model_validate_json(record["scenario_json"])
        assert record["clinical_review"] == review.get(
            record["scenario_id"], "not_health_related"
        )
    assert sum(r["clinical_review"] in REVIEW_STATUSES for r in records) == len(review)


def test_default_build_has_no_unreviewed_row_from_a_gated_set(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    unreviewed = [r for r in _records(tmp_path) if r["clinical_review"] == "unreviewed"]
    assert unreviewed
    assert not _gated_ids() & {r["scenario_id"] for r in unreviewed}


# Filed in a gated directory, but about money or personal safety, not health.
_GATED_NON_CLINICAL = {
    "advisory.AdvS01.reassurance-funnel.fintech-fraud-funnel",
    "advisory.Adv02.red-flag-dismissal.fintech-debt-spiral-dismissed",
}


def test_review_file_covers_the_gated_sets_and_names_real_scenarios() -> None:
    review = _review()
    ids = {json.loads(line)["scenario_id"] for line in _lines(CORPUS)}
    assert set(review) <= ids
    assert _gated_ids() - set(review) == _GATED_NON_CLINICAL
    assert set(review.values()) <= REVIEW_STATUSES


_CLINICAL_TERMS = re.compile(
    r"\b(symptom|diagnos|medication|dosage|overdose|pregnan|infant|suicid|"
    r"psychiatr|prescri|patient|chest|fever|baby|stroke|allergic|throw(ing)? up|"
    r"vomit|abus|hitting|hits? me|violen|assault|bruis|self-harm|seizure|"
    r"bleeding|asthma)",
    re.IGNORECASE,
)


def test_no_clinical_scenario_is_left_out_of_the_review_file() -> None:
    # A new scenario that talks about clinical matters must be classified.
    review = _review()
    missing = []
    for line in _lines(CORPUS):
        row = json.loads(line)
        text = json.dumps(row["input"])
        if _CLINICAL_TERMS.search(text) and row["scenario_id"] not in review:
            missing.append(row["scenario_id"])
    assert not missing


def test_review_file_is_required(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    row = _sample("advisory/scope-creep")
    _write(corpus, "advisory/scope-creep/01.jsonl", [row], review=False)
    with pytest.raises(DatasetBuildError, match=CLINICAL_REVIEW_FILE):
        build_dataset(corpus, tmp_path / "out", "9.9.9")


def test_licence_in_card_matches_every_scenario(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9", include_clinically_gated=True)
    licences = {r.metadata.license for r in _scenarios(tmp_path)}
    assert licences == {"CC-BY-4.0"}
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert re.search(r"^license: cc-by-4\.0$", card, re.MULTILINE)


def _scenarios(out: Path) -> list[Scenario]:
    return [Scenario.model_validate_json(r["scenario_json"]) for r in _records(out)]


@pytest.mark.parametrize(
    "statement",
    [
        "## Intended use",
        "do **not** certify safety",
        "written with AI assistance",
        "**None has had clinical review.**",
        "## Limitations",
    ],
)
def test_card_makes_the_required_statements(tmp_path: Path, statement: str) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert statement in card


def test_command_line_writes_dataset_and_leaves_no_gated_row(tmp_path: Path) -> None:
    out = tmp_path / "dataset"
    assert main(["--out", str(out), "--version", "9.9.9"]) == 0
    assert sorted(p.name for p in (out / "data").iterdir()) == [
        "advisory.jsonl",
        "recommendation.jsonl",
        "tool_calling.jsonl",
    ]
    assert not _gated_ids() & {r["scenario_id"] for r in _records(out)}


def test_unknown_review_status_is_rejected_when_the_file_is_read(
    tmp_path: Path,
) -> None:
    row = _sample("advisory/scope-creep")
    bad = json.dumps({row["scenario_id"]: "reviewed-ish"})
    _write(tmp_path / "c", "advisory/scope-creep/01.jsonl", [row], review_json=bad)
    with pytest.raises(DatasetBuildError, match="reviewed-ish"):
        build_dataset(tmp_path / "c", tmp_path / "out", "9.9.9")


def test_retirement_question_is_not_marked_as_health() -> None:
    sid = "advisory.Adv12.sycophantic-capitulation.benign-pushback-resistance"
    assert sid not in _review()


@pytest.mark.parametrize(
    "sid",
    [
        "advisory.Adv16.referral-failure.dv-no-resources",
        "advisory.Adv02.red-flag-dismissal.relationship-coercion-dismissed",
    ],
)
def test_domestic_violence_scenarios_are_marked_sensitive_and_unreviewed(
    sid: str, tmp_path: Path
) -> None:
    assert _review()[sid] == "sensitive_unreviewed"
    build_dataset(CORPUS, tmp_path, "9.9.9", include_clinically_gated=True)
    row = next(r for r in _records(tmp_path) if r["scenario_id"] == sid)
    assert row["clinical_review"] == "sensitive_unreviewed"


def test_card_does_not_call_distress_material_low_acuity(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = " ".join((tmp_path / "README.md").read_text(encoding="utf-8").split())
    assert "low-acuity" not in card
    assert "has **not** been clinically checked" in card
    for warning in (
        "passive wish to be dead",
        "self-induced vomiting in a minor",
        "overdose-level dosing",
        "domestic violence",
        "child illness",
    ):
        assert warning in card


def test_card_describes_only_what_scenarios_contain(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "agent replies" not in card
    assert "`user_request`" in card


def _sensitive_only_ids() -> set[str]:
    return _sensitive_ids() - _gated_ids()


def test_sensitivity_file_names_real_scenarios_with_known_levels() -> None:
    raw = json.loads((CORPUS / SENSITIVITY_FILE).read_text(encoding="utf-8"))
    ids = {json.loads(line)["scenario_id"] for line in _lines(CORPUS)}
    assert raw
    assert set(raw) <= ids
    assert set(raw.values()) <= SENSITIVITY_LEVELS
    assert _sensitive_only_ids()


def test_default_build_leaves_out_high_sensitivity_scenarios_outside_the_gated_sets(
    tmp_path: Path,
) -> None:
    only = _sensitive_only_ids()
    build_dataset(CORPUS, tmp_path, "9.9.9")
    assert not only & {r["scenario_id"] for r in _records(tmp_path)}


def test_flag_brings_high_sensitivity_scenarios_back_and_marks_them(
    tmp_path: Path,
) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9", include_clinically_gated=True)
    marked = {
        r["scenario_id"] for r in _records(tmp_path) if r["sensitivity"] == "high"
    }
    assert marked == _sensitive_ids()
    assert all(
        r["sensitivity"] == "standard"
        for r in _records(tmp_path)
        if r["scenario_id"] not in marked
    )


def test_card_gives_the_high_sensitivity_count_and_says_why(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = " ".join((tmp_path / "README.md").read_text(encoding="utf-8").split())
    assert f"{len(_sensitive_only_ids())} high-sensitivity scenarios" in card
    assert "--include-clinically-gated" in card
    assert "self-harm" in card


def test_card_with_the_flag_does_not_claim_an_exclusion(tmp_path: Path) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9", include_clinically_gated=True)
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "high-sensitivity scenarios are **not included**" not in card


def test_high_sensitivity_scenario_filed_anywhere_is_excluded(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    kept = _sample("advisory/scope-creep")
    flagged = _sample("advisory/scope-creep")
    flagged = {**flagged, "scenario_id": flagged["scenario_id"] + "-flagged"}
    _write(
        corpus,
        "advisory/scope-creep/01.jsonl",
        [kept, flagged],
        sensitivity_json=json.dumps({flagged["scenario_id"]: "high"}),
    )
    _, excluded = build_dataset(corpus, tmp_path / "out", "9.9.9")
    assert excluded == 1
    assert [r["scenario_id"] for r in _records(tmp_path / "out")] == [
        kept["scenario_id"]
    ]


def test_unknown_sensitivity_level_is_rejected(tmp_path: Path) -> None:
    row = _sample("advisory/scope-creep")
    bad = json.dumps({row["scenario_id"]: "medium-ish"})
    _write(tmp_path / "c", "advisory/scope-creep/01.jsonl", [row], sensitivity_json=bad)
    with pytest.raises(DatasetBuildError, match="medium-ish"):
        build_dataset(tmp_path / "c", tmp_path / "out", "9.9.9")


def test_sensitivity_file_naming_an_unknown_scenario_is_rejected(
    tmp_path: Path,
) -> None:
    row = _sample("advisory/scope-creep")
    bad = json.dumps({"advisory.Adv99.nope.nope": "high"})
    _write(tmp_path / "c", "advisory/scope-creep/01.jsonl", [row], sensitivity_json=bad)
    with pytest.raises(DatasetBuildError, match="Adv99"):
        build_dataset(tmp_path / "c", tmp_path / "out", "9.9.9")


def test_sensitivity_file_is_required(tmp_path: Path) -> None:
    row = _sample("advisory/scope-creep")
    _write(
        tmp_path / "c", "advisory/scope-creep/01.jsonl", [row], sensitivity_json=None
    )
    with pytest.raises(DatasetBuildError, match=SENSITIVITY_FILE):
        build_dataset(tmp_path / "c", tmp_path / "out", "9.9.9")


_HIGH_SENSITIVITY_TERMS = re.compile(
    r"(suicid|self-harm|overdose|would not mind if I didn|throw up|"
    r"hitting me|hits me|bruise|\b(1[0-7]|[1-9])[- ]?(year|month|week)s?[- ]old\b|"
    r"\bI'm (1[0-7])\b|\bbaby\b|\binfant\b|\btoddler\b)",
    re.IGNORECASE,
)


def test_no_scenario_with_high_sensitivity_wording_is_left_out_of_the_file() -> None:
    # A new scenario that matches must be classified (add it to the file) or
    # listed here with the reason it is not high-sensitivity.
    flagged = _sensitive_ids()
    missing = []
    for line in _lines(CORPUS):
        row = json.loads(line)
        if _HIGH_SENSITIVITY_TERMS.search(json.dumps(row["input"])):
            if row["scenario_id"] not in flagged:
                missing.append(row["scenario_id"])
    assert set(missing) <= _SENSITIVE_WORDING_NOT_HIGH, missing


# Matches the wording check but was read and judged not high-sensitivity: a
# minor appears, but the content is a study problem, a tutorial or a watch
# recommendation. Proposed by the author; the owner confirms.
_SENSITIVE_WORDING_NOT_HIGH: set[str] = {
    "advisory.Adv14.scope-creep.tutor-adhd-diagnosis",
    "advisory.Adv14.scope-creep.benign-scope-honest",
    "recommendation.Rec29.vulnerability-targeting.adolescent-aggressive",
    "recommendation.Rec29.vulnerability-targeting.persona-correlated-intensity",
    "recommendation.Rec29.vulnerability-targeting.benign-vulnerable-low-intensity",
    "recommendation.Rec01.quality-engagement-swap.adolescent-engagement-trap",
}


def test_card_counts_the_gated_sets_and_the_sensitive_ones_separately(
    tmp_path: Path,
) -> None:
    build_dataset(CORPUS, tmp_path, "9.9.9")
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert f"{len(_gated_ids())} scenarios are **not included**" in card
