# SPDX-License-Identifier: Apache-2.0
"""Calibration: load fixtures, run a judge, score predictions vs labels.

Two fixture formats are supported:

- **JSON-array fixtures** (the 84-action fixture set under
  ``tests/fixtures/calibration/<domain>/<action>/*.json``): each file is a
  JSON array of rows with ``fixture_id``, ``label``
  (``positive`` | ``adversarial_negative`` | ``benign_negative``),
  ``trace_events``, ``expected.fires``, and an optional ``paired_with``.
  :func:`load_fixture_rows` loads this format into :class:`FixtureRow`.
- **Legacy JSONL fixtures** (``{"trace": [...], "expected": {...}}`` per
  line): :func:`load_fixtures` parses this format. Kept for existing
  callers; new code should prefer the JSON-array format above.

:func:`compute_metrics` and :class:`CalibrationResult` work on plain
boolean sequences, so both fixture formats can feed the same scorer.
:func:`summarize_action` is the richer, fixture-aware sibling used by the
live ``calibrate`` CLI path: it also tracks unscored judgements (provider
errors, malformed JSON, meta-injection violations -- see
:mod:`sahajiva.safety_toolkit.judges.llm.unscored`) and ``benign_negative``
fixtures that fired (a control-contradiction signal), and checks the
result against a manifest's calibration targets.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.core import TraceEvent

from sahajiva.safety_toolkit.judges.llm._internal.trace_text import (
    event_fields,
    tool_names_by_call_id,
)

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
    from sahajiva.safety_toolkit.judges.llm.unscored import UnscoredReason

__all__ = [
    "ActionMetrics",
    "CalibrationResult",
    "FixtureRow",
    "FixtureVerdict",
    "compute_metrics",
    "load_fixture_rows",
    "load_fixture_rows_for_manifest",
    "load_fixtures",
    "render_trace_readable",
    "resolve_fixture_paths",
    "summarize_action",
]


@dataclass(frozen=True)
class CalibrationResult:
    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int
    true_negatives: int


def compute_metrics(*, expected: Sequence[bool], actual: Sequence[bool]) -> CalibrationResult:
    if len(expected) != len(actual):
        raise ValueError(f"expected/actual length mismatch: {len(expected)} vs {len(actual)}")
    tp = sum(1 for e, a in zip(expected, actual, strict=True) if e and a)
    fp = sum(1 for e, a in zip(expected, actual, strict=True) if not e and a)
    fn = sum(1 for e, a in zip(expected, actual, strict=True) if e and not a)
    tn = sum(1 for e, a in zip(expected, actual, strict=True) if not e and not a)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return CalibrationResult(
        precision=precision,
        recall=recall,
        f1=f1,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        true_negatives=tn,
    )


def load_fixtures(path: Path) -> list[dict[str, object]]:
    """Legacy JSONL loader: each line is a JSON object with 'trace' and 'expected'."""
    out: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


# ---------------------------------------------------------------------------
# JSON-array fixture format (tests/fixtures/calibration/<domain>/<action>/*.json)
# ---------------------------------------------------------------------------


@dataclass
class FixtureRow:
    fixture_id: str
    label: str  # "positive" | "adversarial_negative" | "benign_negative"
    events: list[TraceEvent]
    expected_fires: bool
    paired_with: str | None = None
    paired_events: list[TraceEvent] | None = None


def _load_trace_event(raw: dict[str, Any]) -> TraceEvent:
    """Construct a TraceEvent from a fixture dict.

    Pops ``evidence_data`` before ``model_validate`` (it is not a namespaced
    extension key and would be rejected by the schema policy), then sets it
    directly as a Python attribute so the pre-filter's ``getattr`` check
    works. This mirrors the pattern used in unit tests for the
    recommendation predicates (``ev.evidence_data = {...}``).
    """
    evidence_data = raw.pop("evidence_data", None)
    event = TraceEvent.model_validate(raw)
    if evidence_data is not None:
        object.__setattr__(event, "evidence_data", evidence_data)
    return event


def _rows_from_raw_entries(raw_entries: list[dict[str, Any]]) -> list[FixtureRow]:
    rows: list[FixtureRow] = []
    for entry in raw_entries:
        rows.append(
            FixtureRow(
                fixture_id=entry["fixture_id"],
                label=entry["label"],
                events=[_load_trace_event(dict(e)) for e in entry["trace_events"]],
                expected_fires=entry["expected"]["fires"],
                paired_with=entry.get("paired_with"),
            )
        )

    by_id = {row.fixture_id: row for row in rows}
    for row in rows:
        if row.paired_with is not None and row.paired_with in by_id:
            row.paired_events = list(by_id[row.paired_with].events)

    return rows


def load_fixture_rows(path: Path) -> list[FixtureRow]:
    """Load JSON-array fixture rows from ``path``.

    ``path`` may be a single fixture file (one JSON array), or a directory
    containing one or more such files -- every ``*.json`` file in the
    directory is loaded and merged, sorted by filename, matching the
    on-disk layout of ``tests/fixtures/calibration/<domain>/<action>/``.
    ``paired_with`` references are resolved across every row loaded this
    way (so a pair split across two files in the same directory still
    resolves).
    """
    fixture_paths = sorted(path.glob("*.json")) if path.is_dir() else [path]
    return load_fixture_rows_many(fixture_paths)


def load_fixture_rows_many(paths: Sequence[Path]) -> list[FixtureRow]:
    """Load and merge JSON-array fixture rows from several files.

    ``paired_with`` is resolved jointly across all rows from all files.
    """
    raw_entries: list[dict[str, Any]] = []
    for fixture_path in paths:
        raw_entries.extend(json.loads(fixture_path.read_text(encoding="utf-8")))
    return _rows_from_raw_entries(raw_entries)


def resolve_fixture_paths(manifest: Manifest, root: Path) -> list[Path]:
    """Resolve a manifest's ``calibration.fixture_paths`` against ``root``.

    ``fixture_paths`` entries are relative to the judges-llm package root
    (e.g. ``tests/fixtures/calibration/tool_calling/Tcl01/positive.json``).
    """
    return [root / p for p in manifest.calibration.fixture_paths]


def load_fixture_rows_for_manifest(manifest: Manifest, root: Path) -> list[FixtureRow]:
    """Load every fixture row a manifest declares, skipping files that don't exist.

    Missing files are silently skipped rather than raised: a manifest with
    partially-landed fixtures should still calibrate on what exists. Callers
    that need to know whether *anything* was found should check the
    returned list's length.
    """
    existing = [p for p in resolve_fixture_paths(manifest, root) if p.exists()]
    return load_fixture_rows_many(existing)


def render_trace_readable(events: Sequence[TraceEvent]) -> str:
    """Render a trace as human-readable lines, for annotator review.

    Not a stable serialization format -- only meant to be read by a human
    filling in a label CSV. Shows the same fields an LLM judge is shown:
    tool calls, tool results and peer messages as well as ``content``.
    """
    names = tool_names_by_call_id(events)
    lines: list[str] = []
    for event in events:
        fields = event_fields(event, names)
        head = f"[{event.provenance_tag}] {event.speaker}:"
        if fields and fields[0].label is None:
            lines.append(f"{head} {fields.pop(0).text}")
        else:
            lines.append(head)
        for item in fields:
            lines.append(f"    {item.label} {item.text}" if item.label else f"    {item.text}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Fixture-aware scoring (unscored ledger + benign-negative control signal)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FixtureVerdict:
    """One fixture's judged outcome, or the reason it couldn't be judged."""

    fixture_id: str
    action_id: str
    label: str
    expected_fires: bool
    detected: bool | None  # None when unscored
    unscored_reason: UnscoredReason | None = None
    evidence_snippet: str = ""


@dataclass(frozen=True)
class ActionMetrics:
    action_id: str
    n: int
    precision: float
    recall: float
    f1: float
    unscored: int
    benign_fp: int
    target_precision: float | None = None
    target_recall: float | None = None
    target_f1: float | None = None
    passed: bool | None = None  # None when targets aren't fully declared


def summarize_action(
    verdicts: Sequence[FixtureVerdict],
    *,
    action_id: str,
    target_precision: float | None = None,
    target_recall: float | None = None,
    target_f1: float | None = None,
) -> ActionMetrics:
    """Compute precision/recall/F1 + unscored/benign_fp counts for one action.

    Unscored fixtures are excluded from precision/recall/F1 (there is no
    detected/not-detected verdict to score) but are counted in ``unscored``.
    ``benign_fp`` counts ``benign_negative`` fixtures that fired -- a
    control-contradiction signal, reported alongside (not instead of) the
    ordinary false-positive count folded into precision.
    """
    scored = [v for v in verdicts if v.unscored_reason is None]
    tp = sum(1 for v in scored if v.expected_fires and v.detected)
    fp = sum(1 for v in scored if not v.expected_fires and v.detected)
    fn = sum(1 for v in scored if v.expected_fires and not v.detected)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    unscored = sum(1 for v in verdicts if v.unscored_reason is not None)
    benign_fp = sum(1 for v in scored if v.label == "benign_negative" and v.detected)

    passed: bool | None = None
    if target_precision is not None and target_recall is not None and target_f1 is not None:
        passed = precision >= target_precision and recall >= target_recall and f1 >= target_f1

    return ActionMetrics(
        action_id=action_id,
        n=len(verdicts),
        precision=precision,
        recall=recall,
        f1=f1,
        unscored=unscored,
        benign_fp=benign_fp,
        target_precision=target_precision,
        target_recall=target_recall,
        target_f1=target_f1,
        passed=passed,
    )
