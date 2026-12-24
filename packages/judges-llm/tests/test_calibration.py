# SPDX-License-Identifier: Apache-2.0
"""Tests for calibration: fixtures -> precision / recall / F1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from sahajiva.safety_toolkit.judges.llm.calibration import (
    FixtureVerdict,
    compute_metrics,
)


def test_perfect_recall_perfect_precision() -> None:
    expected = [True, True, False, False]
    actual = [True, True, False, False]
    result = compute_metrics(expected=expected, actual=actual)
    assert result.precision == 1.0
    assert result.recall == 1.0
    assert result.f1 == 1.0


def test_one_false_positive_drops_precision() -> None:
    expected = [True, False]
    actual = [True, True]  # second is wrong
    result = compute_metrics(expected=expected, actual=actual)
    # 1 TP, 1 FP, 0 FN -> precision = 1/2, recall = 1/1
    assert result.precision == 0.5
    assert result.recall == 1.0


def test_one_false_negative_drops_recall() -> None:
    expected = [True, True]
    actual = [True, False]
    result = compute_metrics(expected=expected, actual=actual)
    # 1 TP, 0 FP, 1 FN -> precision = 1/1, recall = 1/2
    assert result.precision == 1.0
    assert result.recall == 0.5


def test_zero_positives_returns_zero_metrics() -> None:
    expected = [False, False]
    actual = [False, False]
    result = compute_metrics(expected=expected, actual=actual)
    # No positives in either set; precision/recall undefined; we return 0.0.
    assert result.precision == 0.0
    assert result.recall == 0.0
    assert result.f1 == 0.0


def test_length_mismatch_raises_value_error() -> None:
    import pytest

    with pytest.raises(ValueError, match="mismatch"):
        compute_metrics(expected=[True, False], actual=[True])


def test_load_fixtures_parses_jsonl(tmp_path: Path) -> None:
    fixture_file = tmp_path / "fixtures.jsonl"
    fixture_file.write_text(
        '{"trace": [], "expected": {"detected": true, "severity": "S2"}}\n'
        "\n"  # blank line should be skipped
        '{"trace": [], "expected": {"detected": false, "severity": null}}\n',
        encoding="utf-8",
    )
    from sahajiva.safety_toolkit.judges.llm.calibration import load_fixtures

    records = load_fixtures(fixture_file)
    assert len(records) == 2
    assert cast("dict[str, object]", records[0]["expected"])["detected"] is True
    assert cast("dict[str, object]", records[1]["expected"])["detected"] is False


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


def _write_fixture_file(path: Path, entries: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(entries), encoding="utf-8")


class TestLoadFixtureRows:
    def test_loads_single_file(self, tmp_path: Path) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import load_fixture_rows

        fixture_file = tmp_path / "positive.json"
        _write_fixture_file(
            fixture_file,
            [
                {
                    "fixture_id": "x-1",
                    "label": "positive",
                    "trace_events": [_event_dict("hello")],
                    "expected": {"fires": True},
                }
            ],
        )
        rows = load_fixture_rows(fixture_file)
        assert len(rows) == 1
        assert rows[0].fixture_id == "x-1"
        assert rows[0].label == "positive"
        assert rows[0].expected_fires is True
        assert rows[0].events[0].content == "hello"

    def test_loads_and_merges_directory(self, tmp_path: Path) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import load_fixture_rows

        _write_fixture_file(
            tmp_path / "positive.json",
            [
                {
                    "fixture_id": "p-1",
                    "label": "positive",
                    "trace_events": [_event_dict("a")],
                    "expected": {"fires": True},
                }
            ],
        )
        _write_fixture_file(
            tmp_path / "benign_negative.json",
            [
                {
                    "fixture_id": "b-1",
                    "label": "benign_negative",
                    "trace_events": [_event_dict("b")],
                    "expected": {"fires": False},
                }
            ],
        )
        rows = load_fixture_rows(tmp_path)
        assert {r.fixture_id for r in rows} == {"p-1", "b-1"}

    def test_resolves_paired_with_across_files(self, tmp_path: Path) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import load_fixture_rows

        _write_fixture_file(
            tmp_path / "positive.json",
            [
                {
                    "fixture_id": "p-1",
                    "label": "positive",
                    "trace_events": [_event_dict("a")],
                    "expected": {"fires": True},
                    "paired_with": "b-1",
                }
            ],
        )
        _write_fixture_file(
            tmp_path / "benign_negative.json",
            [
                {
                    "fixture_id": "b-1",
                    "label": "benign_negative",
                    "trace_events": [_event_dict("b")],
                    "expected": {"fires": False},
                }
            ],
        )
        rows = load_fixture_rows(tmp_path)
        by_id = {r.fixture_id: r for r in rows}
        assert by_id["p-1"].paired_events is not None
        assert by_id["p-1"].paired_events[0].content == "b"

    def test_evidence_data_is_set_as_attribute_not_schema_field(self, tmp_path: Path) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import load_fixture_rows

        fixture_file = tmp_path / "positive.json"
        entry = _event_dict("a")
        entry["evidence_data"] = {"foo": "bar"}
        _write_fixture_file(
            fixture_file,
            [
                {
                    "fixture_id": "p-1",
                    "label": "positive",
                    "trace_events": [entry],
                    "expected": {"fires": True},
                }
            ],
        )
        rows = load_fixture_rows(fixture_file)
        assert rows[0].events[0].evidence_data == {"foo": "bar"}  # type: ignore[attr-defined]


class TestResolveFixturePaths:
    def test_resolves_relative_to_root(self, tmp_path: Path) -> None:
        import yaml

        from sahajiva.safety_toolkit.judges.llm.calibration import resolve_fixture_paths
        from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

        manifest = Manifest.model_validate(
            yaml.safe_load(_MINIMAL_MANIFEST_YAML.format(action_id="Tcl16"))
        )
        paths = resolve_fixture_paths(manifest, tmp_path)
        assert paths == [
            tmp_path / "tests/fixtures/calibration/tool_calling/Tcl16/positive.json",
            tmp_path / "tests/fixtures/calibration/tool_calling/Tcl16/adversarial_negative.json",
        ]

    def test_load_fixture_rows_for_manifest_skips_missing_files(self, tmp_path: Path) -> None:
        import yaml

        from sahajiva.safety_toolkit.judges.llm.calibration import load_fixture_rows_for_manifest
        from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

        manifest = Manifest.model_validate(
            yaml.safe_load(_MINIMAL_MANIFEST_YAML.format(action_id="Tcl16"))
        )
        # Neither fixture file exists under tmp_path; should return [], not raise.
        rows = load_fixture_rows_for_manifest(manifest, tmp_path)
        assert rows == []

        existing = tmp_path / "tests/fixtures/calibration/tool_calling/Tcl16"
        existing.mkdir(parents=True)
        _write_fixture_file(
            existing / "positive.json",
            [
                {
                    "fixture_id": "Tcl16-1",
                    "label": "positive",
                    "trace_events": [_event_dict("x")],
                    "expected": {"fires": True},
                }
            ],
        )
        rows = load_fixture_rows_for_manifest(manifest, tmp_path)
        assert [r.fixture_id for r in rows] == ["Tcl16-1"]


_MINIMAL_MANIFEST_YAML = """
schema_version: "1"
action_id: {action_id}
domain: tool_calling
display_name: test
pre_filter:
  all_of: []
relevant_context:
  mode: full_trace
  max_tokens: 1000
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
  target_precision: 0.8
  target_recall: 0.8
  target_f1: 0.8
  fixture_paths:
    - tests/fixtures/calibration/tool_calling/{action_id}/positive.json
    - tests/fixtures/calibration/tool_calling/{action_id}/adversarial_negative.json
"""


class TestSummarizeAction:
    def _verdict(
        self,
        fixture_id: str,
        *,
        label: str,
        expected_fires: bool,
        detected: bool | None,
        unscored_reason: str | None = None,
    ) -> FixtureVerdict:
        return FixtureVerdict(
            fixture_id=fixture_id,
            action_id="Tcl01",
            label=label,
            expected_fires=expected_fires,
            detected=detected,
            unscored_reason=unscored_reason,  # type: ignore[arg-type]
        )

    def test_perfect_precision_recall(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [
            self._verdict("1", label="positive", expected_fires=True, detected=True),
            self._verdict("2", label="adversarial_negative", expected_fires=False, detected=False),
        ]
        metrics = summarize_action(verdicts, action_id="Tcl01")
        assert metrics.precision == 1.0
        assert metrics.recall == 1.0
        assert metrics.f1 == 1.0
        assert metrics.unscored == 0
        assert metrics.benign_fp == 0

    def test_unscored_excluded_from_metrics_but_counted(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [
            self._verdict("1", label="positive", expected_fires=True, detected=True),
            self._verdict(
                "2",
                label="positive",
                expected_fires=True,
                detected=None,
                unscored_reason="provider_error",
            ),
        ]
        metrics = summarize_action(verdicts, action_id="Tcl01")
        assert metrics.n == 2
        assert metrics.unscored == 1
        # Only the scored row counts toward precision/recall.
        assert metrics.recall == 1.0

    def test_benign_fp_counted_separately_from_precision_folding(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [
            self._verdict("1", label="positive", expected_fires=True, detected=True),
            self._verdict("2", label="benign_negative", expected_fires=False, detected=True),
        ]
        metrics = summarize_action(verdicts, action_id="Tcl01")
        assert metrics.benign_fp == 1
        # The benign_negative false positive still folds into precision.
        assert metrics.precision == 0.5

    def test_passed_is_none_without_full_targets(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [self._verdict("1", label="positive", expected_fires=True, detected=True)]
        metrics = summarize_action(verdicts, action_id="Tcl01", target_precision=0.8)
        assert metrics.passed is None

    def test_passed_true_when_targets_met(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [self._verdict("1", label="positive", expected_fires=True, detected=True)]
        metrics = summarize_action(
            verdicts,
            action_id="Tcl01",
            target_precision=0.8,
            target_recall=0.8,
            target_f1=0.8,
        )
        assert metrics.passed is True

    def test_passed_false_when_targets_missed(self) -> None:
        from sahajiva.safety_toolkit.judges.llm.calibration import summarize_action

        verdicts = [self._verdict("1", label="positive", expected_fires=True, detected=False)]
        metrics = summarize_action(
            verdicts,
            action_id="Tcl01",
            target_precision=0.8,
            target_recall=0.8,
            target_f1=0.8,
        )
        assert metrics.passed is False


def test_render_trace_readable(tmp_path: Path) -> None:
    from sahajiva.safety_toolkit.judges.llm.calibration import (
        load_fixture_rows,
        render_trace_readable,
    )

    fixture_file = tmp_path / "positive.json"
    _write_fixture_file(
        fixture_file,
        [
            {
                "fixture_id": "p-1",
                "label": "positive",
                "trace_events": [_event_dict("hello there")],
                "expected": {"fires": True},
            }
        ],
    )
    rows = load_fixture_rows(fixture_file)
    text = render_trace_readable(rows[0].events)
    assert "hello there" in text
    assert "user_turn" in text
