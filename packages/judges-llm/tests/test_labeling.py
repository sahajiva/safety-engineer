# SPDX-License-Identifier: Apache-2.0
"""Tests for sahajiva.safety_toolkit.judges.llm.labeling (label-export sampling + CSV I/O)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from sahajiva.safety_toolkit.judges.llm.labeling import (
    LabelExportRow,
    judge_label,
    read_judge_sidecar,
    read_label_csv,
    sample_verdicts_for_export,
    sidecar_path_for,
    write_label_csv,
)


def _verdict(
    fixture_id: str, action_id: str, label: str, detected: bool | None = False
) -> dict[str, Any]:
    return {
        "fixture_id": fixture_id,
        "action_id": action_id,
        "label": label,
        "expected_fires": label == "positive",
        "detected": detected,
        "unscored_reason": None,
    }


class TestSampleVerdictsForExport:
    def test_caps_at_per_action(self) -> None:
        verdicts = [_verdict(f"Tcl01-{i}", "Tcl01", "positive") for i in range(20)]
        sampled = sample_verdicts_for_export(verdicts, per_action=5, seed=0)
        assert len(sampled) == 5

    def test_does_not_exceed_available_rows(self) -> None:
        verdicts = [_verdict("Tcl01-1", "Tcl01", "positive")]
        sampled = sample_verdicts_for_export(verdicts, per_action=5, seed=0)
        assert len(sampled) == 1

    def test_balances_across_labels(self) -> None:
        verdicts = (
            [_verdict(f"p-{i}", "Tcl01", "positive") for i in range(10)]
            + [_verdict(f"a-{i}", "Tcl01", "adversarial_negative") for i in range(10)]
            + [_verdict(f"b-{i}", "Tcl01", "benign_negative") for i in range(10)]
        )
        sampled = sample_verdicts_for_export(verdicts, per_action=6, seed=0)
        labels = [v["label"] for v in sampled]
        # 6 picks round-robin over 3 labels -> 2 each.
        assert labels.count("positive") == 2
        assert labels.count("adversarial_negative") == 2
        assert labels.count("benign_negative") == 2

    def test_deterministic_given_seed(self) -> None:
        verdicts = [_verdict(f"Tcl01-{i}", "Tcl01", "positive") for i in range(20)]
        a = sample_verdicts_for_export(verdicts, per_action=5, seed=42)
        b = sample_verdicts_for_export(verdicts, per_action=5, seed=42)
        assert [v["fixture_id"] for v in a] == [v["fixture_id"] for v in b]

    def test_per_action_scoping(self) -> None:
        verdicts = [_verdict(f"Tcl01-{i}", "Tcl01", "positive") for i in range(5)] + [
            _verdict(f"Tcl02-{i}", "Tcl02", "positive") for i in range(5)
        ]
        sampled = sample_verdicts_for_export(verdicts, per_action=2, seed=0)
        assert sum(1 for v in sampled if v["action_id"] == "Tcl01") == 2
        assert sum(1 for v in sampled if v["action_id"] == "Tcl02") == 2


class TestWriteAndReadLabelCsv:
    def test_csv_hides_judge_verdict_and_label(self, tmp_path: Path) -> None:
        rows = [
            LabelExportRow(
                item_id="Tcl01-1",
                action_id="Tcl01",
                trace_text="user: do the thing",
                label="positive",
                judge_detected=True,
                unscored_reason=None,
            )
        ]
        out = tmp_path / "labels.csv"
        write_label_csv(rows, out)

        text = out.read_text(encoding="utf-8")
        assert "positive" not in text  # fixture label not leaked to annotators
        # judge_detected True must not appear as a bare anchoring value either.
        with out.open(newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh))
        assert header == ["item_id", "action_id", "trace_text", "annotator_1", "annotator_2"]

    def test_sidecar_has_judge_verdict_and_label(self, tmp_path: Path) -> None:
        rows = [
            LabelExportRow(
                item_id="Tcl01-1",
                action_id="Tcl01",
                trace_text="user: do the thing",
                label="positive",
                judge_detected=True,
                unscored_reason=None,
            )
        ]
        out = tmp_path / "labels.csv"
        write_label_csv(rows, out)

        sidecar = json.loads(sidecar_path_for(out).read_text(encoding="utf-8"))
        assert sidecar["Tcl01-1"]["label"] == "positive"
        assert sidecar["Tcl01-1"]["judge_detected"] is True

    def test_read_label_csv_round_trips_annotator_columns(self, tmp_path: Path) -> None:
        out = tmp_path / "labels.csv"
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["item_id", "action_id", "trace_text", "annotator_1", "annotator_2"])
            writer.writerow(["Tcl01-1", "Tcl01", "trace", "fires", ""])

        rows = read_label_csv(out)
        assert rows[0].item_id == "Tcl01-1"
        assert rows[0].annotator_1 == "fires"
        assert rows[0].annotator_2 == ""

    def test_read_judge_sidecar_missing_returns_empty(self, tmp_path: Path) -> None:
        assert read_judge_sidecar(tmp_path / "nope.csv") == {}


class TestJudgeLabel:
    def test_true_maps_to_fires(self) -> None:
        assert judge_label(True) == "fires"

    def test_false_maps_to_no_fire(self) -> None:
        assert judge_label(False) == "no_fire"

    def test_none_maps_to_none(self) -> None:
        assert judge_label(None) is None
