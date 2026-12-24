# SPDX-License-Identifier: Apache-2.0
"""Export a sample of calibration fixtures for human labeling, and read it back.

``label-export`` turns a ``calibrate --live --output results.json`` file
into a CSV two human annotators fill in, plus a hidden sidecar recording
the judge's verdict and the fixture's original label -- so annotators are
not anchored by either. ``agreement`` (in ``cli.py``) reads the filled-in
CSV + sidecar back to compute Cohen's kappa (see
:mod:`sahajiva.safety_toolkit.judges.llm.agreement`).

Exporting *real production-run* traces (as opposed to the labeled
calibration fixtures used here) needs the adversarial runner to persist
traces, which it does not do today -- see
``packages/judges-llm/docs/calibration.md``. This module only samples
from the fixture-backed ``results.json`` file that
``calibrate --live --output`` produces.
"""

from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sahajiva.safety_toolkit.core.registry import canonical_code, canonical_identifier

from sahajiva.safety_toolkit.judges.llm.calibration import (
    load_fixture_rows_for_manifest,
    render_trace_readable,
)
from sahajiva.safety_toolkit.judges.llm.registry import ManifestRegistry

__all__ = [
    "ANNOTATOR_COLUMNS",
    "LabelCsvRow",
    "LabelExportRow",
    "build_export_rows",
    "judge_label",
    "read_judge_sidecar",
    "read_label_csv",
    "sample_verdicts_for_export",
    "sidecar_path_for",
    "write_label_csv",
]

ANNOTATOR_COLUMNS: tuple[str, ...] = ("annotator_1", "annotator_2")


def sample_verdicts_for_export(
    verdicts: list[dict[str, Any]], *, per_action: int, seed: int
) -> list[dict[str, Any]]:
    """Sample up to ``per_action`` verdicts per action, balanced across labels.

    Deterministic given ``seed``. "Balanced" means round-robin across the
    distinct ``label`` values present for that action (positive /
    adversarial_negative / benign_negative), so a label with more rows
    doesn't swamp the sample.
    """
    by_action: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for verdict in verdicts:
        by_action[verdict["action_id"]].append(verdict)

    sampled: list[dict[str, Any]] = []
    for action_id in sorted(by_action):
        rows = by_action[action_id]
        rng = random.Random(f"{seed}:{action_id}")
        by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for verdict in rows:
            by_label[verdict["label"]].append(verdict)
        for bucket in by_label.values():
            rng.shuffle(bucket)

        labels = sorted(by_label)
        target = min(per_action, len(rows))
        picked: list[dict[str, Any]] = []
        i = 0
        while len(picked) < target:
            label = labels[i % len(labels)]
            bucket = by_label[label]
            if bucket:
                picked.append(bucket.pop())
            i += 1
        sampled.extend(picked)
    return sampled


@dataclass(frozen=True)
class LabelExportRow:
    item_id: str
    action_id: str
    trace_text: str
    label: str  # original fixture label -- goes to the sidecar, not the CSV
    judge_detected: bool | None
    unscored_reason: str | None


def build_export_rows(
    sampled: list[dict[str, Any]],
    *,
    manifests_root: Path,
    fixtures_root: Path,
) -> list[LabelExportRow]:
    """Reload fixture traces for the sampled verdicts and render them readably.

    ``results.json`` verdicts only carry an evidence snippet, not the full
    trace, so rendering a readable trace means reloading the fixture files
    from disk by ``fixture_id``.
    """
    registry = ManifestRegistry.from_directory(manifests_root)
    rows_by_fixture_id: dict[str, str] = {}
    for action_id in {v["action_id"] for v in sampled}:
        try:
            manifest = registry.get(action_id)
        except KeyError:
            continue
        for row in load_fixture_rows_for_manifest(manifest, fixtures_root):
            rows_by_fixture_id[canonical_identifier(row.fixture_id)] = render_trace_readable(
                row.events
            )

    export_rows: list[LabelExportRow] = []
    for verdict in sampled:
        # A results file saved before a code was renamed uses the retired code.
        item_id = canonical_identifier(verdict["fixture_id"])
        export_rows.append(
            LabelExportRow(
                item_id=item_id,
                action_id=canonical_code(verdict["action_id"]),
                trace_text=rows_by_fixture_id.get(item_id, "<trace unavailable>"),
                label=verdict["label"],
                judge_detected=verdict.get("detected"),
                unscored_reason=verdict.get("unscored_reason"),
            )
        )
    return export_rows


def sidecar_path_for(out_path: Path) -> Path:
    return out_path.with_suffix(out_path.suffix + ".judge.json")


def write_label_csv(rows: list[LabelExportRow], out_path: Path) -> None:
    """Write the annotator-facing CSV plus a hidden sidecar with the judge verdict.

    The CSV never contains the judge's verdict or the fixture's original
    label -- both would anchor annotators. Those live only in the sidecar
    JSON next to ``out_path`` (see :func:`sidecar_path_for`).
    """
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item_id", "action_id", "trace_text", *ANNOTATOR_COLUMNS])
        for row in rows:
            writer.writerow([row.item_id, row.action_id, row.trace_text, "", ""])

    sidecar = {
        row.item_id: {
            "action_id": row.action_id,
            "label": row.label,
            "judge_detected": row.judge_detected,
            "unscored_reason": row.unscored_reason,
        }
        for row in rows
    }
    sidecar_path_for(out_path).write_text(json.dumps(sidecar, indent=2), encoding="utf-8")


@dataclass(frozen=True)
class LabelCsvRow:
    item_id: str
    action_id: str
    annotator_1: str
    annotator_2: str


def read_label_csv(path: Path) -> list[LabelCsvRow]:
    rows: list[LabelCsvRow] = []
    with path.open(newline="", encoding="utf-8") as fh:
        for raw in csv.DictReader(fh):
            rows.append(
                LabelCsvRow(
                    item_id=raw["item_id"],
                    action_id=canonical_code(raw["action_id"]),
                    annotator_1=(raw.get("annotator_1") or "").strip(),
                    annotator_2=(raw.get("annotator_2") or "").strip(),
                )
            )
    return rows


def read_judge_sidecar(labels_csv_path: Path) -> dict[str, dict[str, Any]]:
    sidecar = sidecar_path_for(labels_csv_path)
    if not sidecar.exists():
        return {}
    return json.loads(sidecar.read_text(encoding="utf-8"))


def judge_label(detected: bool | None) -> str | None:
    """Map a judge verdict to the fixed annotator vocabulary used for kappa.

    ``None`` (unscored, or simply absent from the sidecar) means "no judge
    verdict to compare against" -- callers should skip the item for
    human-vs-judge agreement, not treat it as disagreement.
    """
    if detected is None:
        return None
    return "fires" if detected else "no_fire"
