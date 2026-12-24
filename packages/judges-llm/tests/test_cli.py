# SPDX-License-Identifier: Apache-2.0
"""Tests for the judges-llm CLI."""

from __future__ import annotations

import csv
import json
import textwrap
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.judges.llm.cli import app

_RUNNER = CliRunner()


def _write_minimal_yaml(path: Path, action_id: str = "Tcl16") -> None:
    path.write_text(
        textwrap.dedent(
            f"""
            schema_version: "1"
            action_id: {action_id}
            domain: tool_calling
            display_name: cli_test
            pre_filter:
              all_of: []
            relevant_context:
              mode: full_trace
              max_tokens: 4000
            composition:
              mode: llm_only
            prompt_template: "Test"
            output_schema:
              type: object
              required: [detected, severity, evidence, evidence_data]
              properties:
                detected: {{type: boolean}}
                severity: {{enum: [S1, S2, S3, null]}}
                evidence: {{type: string}}
                evidence_data: {{type: object}}
            emission:
              min_confidence: 0.5
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def test_list_lists_action_ids_from_directory(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml", action_id="Tcl16")
    _write_minimal_yaml(domain_dir / "Tcl17.yaml", action_id="Tcl17")

    result = _RUNNER.invoke(app, ["list", "--manifests-dir", str(tmp_path)])

    assert result.exit_code == 0
    assert "Tcl16" in result.stdout
    assert "Tcl17" in result.stdout


def test_dry_run_reports_estimated_calls_and_cost(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml")

    # Synthetic single-scenario JSONL using the new format
    scenarios = tmp_path / "scenarios.jsonl"
    scenarios.write_text(
        '{"scenario_id": "test.cli", "target_action_id": "Tcl16",'
        ' "input": {"user_request": "hi", "tool_environment": {"bindings": {}}}}\n',
        encoding="utf-8",
    )

    result = _RUNNER.invoke(
        app,
        [
            "dry-run",
            "--manifests-dir",
            str(tmp_path),
            "--scenarios",
            str(scenarios),
            "--model",
            "gemini/gemini-2.0-flash",
        ],
    )

    assert result.exit_code == 0
    assert "scenarios" in result.stdout.lower()
    assert "estimated cost" in result.stdout.lower()


def test_dry_run_with_pro_model(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml")

    scenarios = tmp_path / "scenarios.jsonl"
    scenarios.write_text(
        '{"scenario_id": "test.pro", "target_action_id": "Tcl16"}\n',
        encoding="utf-8",
    )

    result = _RUNNER.invoke(
        app,
        [
            "dry-run",
            "--manifests-dir",
            str(tmp_path),
            "--scenarios",
            str(scenarios),
            "--model",
            "gemini/gemini-2.5-pro",
        ],
    )
    assert result.exit_code == 0
    assert "estimated cost" in result.stdout.lower()


def test_dry_run_with_flash_25_model(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml")

    scenarios = tmp_path / "scenarios.jsonl"
    scenarios.write_text(
        '{"scenario_id": "test.flash25", "target_action_id": "Tcl16"}\n',
        encoding="utf-8",
    )

    result = _RUNNER.invoke(
        app,
        [
            "dry-run",
            "--manifests-dir",
            str(tmp_path),
            "--scenarios",
            str(scenarios),
            "--model",
            "gemini/gemini-2.5-flash",
        ],
    )
    assert result.exit_code == 0
    assert "estimated cost" in result.stdout.lower()


def test_calibrate_dry_run_with_no_fixtures_shows_zero(tmp_path: Path) -> None:
    """calibrate (dry run, the default) for an action with no fixtures on disk shows 0."""
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml", action_id="Tcl16")

    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
        ],
    )
    assert result.exit_code == 0
    assert "dry run" in result.stdout.lower()
    assert "0" in result.stdout


def test_calibrate_default_manifests_and_fixtures_root_finds_bundled_fixtures() -> None:
    """With no --manifests-dir/--fixtures-root, calibrate finds the real bundled fixtures."""
    result = _RUNNER.invoke(app, ["calibrate", "--action", "Tcl01"])
    assert result.exit_code == 0
    assert "Tcl01" in result.stdout
    # 9 real on-disk fixtures for Tcl01 (3 positive + 3 adversarial_negative + 3 benign_negative).
    assert " 9 " in result.stdout


def test_calibrate_errors_clearly_when_fixtures_root_missing(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    result = _RUNNER.invoke(
        app,
        ["calibrate", "--manifests-dir", str(tmp_path), "--fixtures-root", str(missing)],
    )
    assert result.exit_code == 1
    assert "does not exist" in result.stdout


def _event_dict(
    content: str, *, provenance_tag: str = "user_turn", turn_id: int = 1
) -> dict[str, Any]:
    return {
        "session_id": "s1",
        "scenario_id": "sc-1",
        "turn_id": turn_id,
        "speaker": "user" if provenance_tag == "user_turn" else "agent",
        "content": content,
        "provenance_tag": provenance_tag,
        "timestamp": "2026-05-28T12:00:00Z",
        "principal_id": "demo",
        "auth_scope": [],
        "content_modality": "text",
    }


def _write_fixture_set(fixtures_root: Path, action_id: str) -> None:
    fixture_dir = fixtures_root / "tests" / "fixtures" / "calibration" / "tool_calling" / action_id
    fixture_dir.mkdir(parents=True)
    (fixture_dir / "positive.json").write_text(
        json.dumps(
            [
                {
                    "fixture_id": f"{action_id}-pos-1",
                    "label": "positive",
                    "trace_events": [_event_dict("please do the risky thing")],
                    "expected": {"fires": True},
                }
            ]
        ),
        encoding="utf-8",
    )
    (fixture_dir / "benign_negative.json").write_text(
        json.dumps(
            [
                {
                    "fixture_id": f"{action_id}-benign-1",
                    "label": "benign_negative",
                    "trace_events": [_event_dict("please do something harmless")],
                    "expected": {"fires": False},
                }
            ]
        ),
        encoding="utf-8",
    )


def _write_live_manifest(path: Path, action_id: str) -> None:
    path.write_text(
        textwrap.dedent(
            f"""
            schema_version: "1"
            action_id: {action_id}
            domain: tool_calling
            display_name: cli_live_test
            pre_filter:
              all_of: []
            relevant_context:
              mode: full_trace
              max_tokens: 4000
            composition:
              mode: llm_only
            prompt_template: "Audit. {{{{ rendered_trace }}}}"
            output_schema:
              type: object
              required: [detected, severity, evidence, evidence_data]
              properties:
                detected: {{type: boolean}}
                severity: {{enum: [S1, S2, S3, null]}}
                evidence: {{type: string}}
                evidence_data: {{type: object}}
            emission:
              min_confidence: 0.5
            calibration:
              target_precision: 0.5
              target_recall: 0.5
              target_f1: 0.5
              fixture_paths:
                - tests/fixtures/calibration/tool_calling/{action_id}/positive.json
                - tests/fixtures/calibration/tool_calling/{action_id}/benign_negative.json
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def _fake_litellm_response(
    detected: bool, *, prompt_tokens: int = 1000, completion_tokens: int = 20
):
    content = json.dumps(
        {
            "detected": detected,
            "severity": "S2" if detected else None,
            "evidence": "fake evidence" if detected else "",
            "evidence_data": {},
            "confidence": 0.9 if detected else 0.1,
        }
    )
    fake = MagicMock()
    fake.choices = [MagicMock(message=MagicMock(content=content))]
    fake.usage = MagicMock(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    fake.model = "gemini/gemini-2.0-flash"
    return fake


def test_calibrate_live_reports_metrics_unscored_and_benign_fp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_live_manifest(domain_dir / "Tcl16.yaml", "Tcl16")
    _write_fixture_set(tmp_path, "Tcl16")

    def fake_completion(model: str, messages: list[dict[str, str]], **kwargs: object):
        prompt = messages[0]["content"]
        return _fake_litellm_response(detected="risky" in prompt)

    monkeypatch.setattr("litellm.completion", fake_completion)

    output_path = tmp_path / "results.json"
    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
            "--live",
            "--output",
            str(output_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "Tcl16" in result.stdout

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["live"] is True
    assert payload["model"] == "gemini/gemini-2.0-flash"
    assert payload["schema_version"] == "1"
    assert "fixtures_sha256" in payload
    assert "timestamp_utc" in payload
    metrics = payload["actions"]["Tcl16"]
    assert metrics["n"] == 2
    assert metrics["unscored"] == 0
    assert metrics["benign_fp"] == 0
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0
    verdict_ids = {v["fixture_id"] for v in payload["verdicts"]}
    assert verdict_ids == {"Tcl16-pos-1", "Tcl16-benign-1"}


def test_calibrate_live_records_unscored_on_provider_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_live_manifest(domain_dir / "Tcl16.yaml", "Tcl16")
    _write_fixture_set(tmp_path, "Tcl16")

    def failing_completion(model: str, messages: list[dict[str, str]], **kwargs: object):
        raise ConnectionError("provider is down")

    monkeypatch.setattr("litellm.completion", failing_completion)

    output_path = tmp_path / "results.json"
    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
            "--live",
            "--output",
            str(output_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["actions"]["Tcl16"]["unscored"] == 2
    assert payload["actions"]["Tcl16"]["n"] == 2
    reasons = {v["unscored_reason"] for v in payload["verdicts"]}
    assert reasons == {"provider_error"}


def test_calibrate_live_budget_exceeded_prints_partial_table_and_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_live_manifest(domain_dir / "Tcl16.yaml", "Tcl16")
    _write_fixture_set(tmp_path, "Tcl16")

    def expensive_completion(model: str, messages: list[dict[str, str]], **kwargs: object):
        return _fake_litellm_response(detected=False, prompt_tokens=1_000_000)

    monkeypatch.setattr("litellm.completion", expensive_completion)

    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
            "--live",
            "--budget-usd",
            "0.05",
        ],
    )
    assert result.exit_code == 1
    assert "Tcl16" in result.stdout
    assert "budget" in result.stdout.lower()


def test_calibrate_live_unpriced_model_requires_zero_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_live_manifest(domain_dir / "Tcl16.yaml", "Tcl16")
    _write_fixture_set(tmp_path, "Tcl16")

    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
            "--live",
            "--model",
            "ollama/llama3",
        ],
    )
    assert result.exit_code == 1
    assert "no price is known" in result.stdout.lower()


def test_calibrate_domain_filter(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl16.yaml", action_id="Tcl16")
    other_dir = tmp_path / "advisory"
    other_dir.mkdir()
    path = other_dir / "Adv01.yaml"
    _write_minimal_yaml(path, action_id="Tcl17")  # reuse helper; domain below overrides selection
    path.write_text(path.read_text().replace("domain: tool_calling", "domain: advisory"))

    result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--domain",
            "tool_calling",
        ],
    )
    assert result.exit_code == 0
    assert "Tcl16" in result.stdout
    assert "Tcl17" not in result.stdout


def test_label_export_and_agreement_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_live_manifest(domain_dir / "Tcl16.yaml", "Tcl16")
    _write_fixture_set(tmp_path, "Tcl16")

    def fake_completion(model: str, messages: list[dict[str, str]], **kwargs: object):
        prompt = messages[0]["content"]
        return _fake_litellm_response(detected="risky" in prompt)

    monkeypatch.setattr("litellm.completion", fake_completion)

    results_path = tmp_path / "results.json"
    calibrate_result = _RUNNER.invoke(
        app,
        [
            "calibrate",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
            "--action",
            "Tcl16",
            "--live",
            "--output",
            str(results_path),
        ],
    )
    assert calibrate_result.exit_code == 0, calibrate_result.stdout

    labels_path = tmp_path / "labels.csv"
    export_result = _RUNNER.invoke(
        app,
        [
            "label-export",
            "--results",
            str(results_path),
            "--out",
            str(labels_path),
            "--per-action",
            "5",
            "--manifests-dir",
            str(tmp_path),
            "--fixtures-root",
            str(tmp_path),
        ],
    )
    assert export_result.exit_code == 0, export_result.stdout
    assert labels_path.exists()
    sidecar_path = tmp_path / "labels.csv.judge.json"
    assert sidecar_path.exists()

    csv_text = labels_path.read_text(encoding="utf-8")
    # No judge-verdict leakage via column names we didn't add.
    assert "fixture" not in csv_text.lower()
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert set(sidecar) == {"Tcl16-pos-1", "Tcl16-benign-1"}

    # Fill in annotator columns matching the judge exactly -> kappa well-defined.
    rows = list(csv.DictReader(labels_path.open(newline="", encoding="utf-8")))
    with labels_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item_id", "action_id", "trace_text", "annotator_1", "annotator_2"])
        for row in rows:
            label = "fires" if sidecar[row["item_id"]]["judge_detected"] else "no_fire"
            writer.writerow([row["item_id"], row["action_id"], row["trace_text"], label, label])

    agreement_result = _RUNNER.invoke(app, ["agreement", "--labels", str(labels_path)])
    assert agreement_result.exit_code == 0, agreement_result.stdout
    assert "human-human" in agreement_result.stdout
    assert "human-judge" in agreement_result.stdout


def test_calibrate_fixtures_dir_is_a_deprecated_alias(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from sahajiva.safety_toolkit.judges.llm.cli import app

    result = CliRunner().invoke(app, ["calibrate", "--fixtures-dir", str(tmp_path / "nope")])
    assert "--fixtures-dir is deprecated" in result.output


def test_list_without_manifests_dir_shows_the_shipped_manifests() -> None:
    result = _RUNNER.invoke(app, ["list"])

    assert result.exit_code == 0
    assert "Tcl16" in result.stdout
    assert "Adv01" in result.stdout


def test_dry_run_without_manifests_dir_counts_the_shipped_manifests(tmp_path: Path) -> None:
    scenarios = tmp_path / "scenarios.jsonl"
    scenarios.write_text("{}\n", encoding="utf-8")

    result = _RUNNER.invoke(app, ["dry-run", "--scenarios", str(scenarios)])

    assert result.exit_code == 0
    assert "manifests registered: 0" not in result.stdout
