# SPDX-License-Identifier: Apache-2.0
"""Pre-filter regression harness for LLM-judge manifest packs.

This is NOT a judge-accuracy calibration gate. It uses a stub completion
fn (no real LLM calls) that echoes each fixture's expected answer back, so
the only thing under test is whether the pre-filter + manifest wiring lets
a fixture reach (or correctly skips) the judge at all -- i.e. it is a
regression check on prompt/pre-filter plumbing, not on LLM behaviour. A
judge that is badly calibrated against real traces would still pass this
gate, because the "model" always answers correctly by construction.

Real judge accuracy is measured by the live calibration path:
``safety-toolkit-judges-llm calibrate --live`` (see
``sahajiva.safety_toolkit.judges.llm.calibration`` and
``sahajiva/safety_toolkit/judges/llm/cli.py``), which runs the actual LLM judge
over the same fixture files and reports precision/recall/F1, an
``unscored`` count (provider errors / malformed JSON / meta-injection
violations), and a ``benign_fp`` control-contradiction count.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from sahajiva.safety_toolkit.judges.llm import (
    JudgeLLMClient,
    ManifestDrivenLLMJudge,
)
from sahajiva.safety_toolkit.judges.llm.calibration import FixtureRow, load_fixture_rows

__all__ = ["FixtureRow", "load_fixtures", "run_prefilter_regression"]


def load_fixtures(fixture_dir: Path) -> list[FixtureRow]:
    """Load every *.json fixture file in fixture_dir.

    Thin wrapper over the public, non-test loader
    (:func:`sahajiva.safety_toolkit.judges.llm.calibration.load_fixture_rows`) so
    there is exactly one implementation of the JSON-array fixture format.
    """
    return load_fixture_rows(fixture_dir)


def _fixture_aware_completion_fn(rows: list[FixtureRow]) -> Callable[..., Any]:
    """Return a stub completion fn that echoes the expected output for each fixture.

    Matches the current fixture by scanning the rendered prompt for the
    content of each row's first user_turn event. This is a sufficient
    correlation for this regression harness; it is not a robust dispatcher
    for production use, and it is precisely why this harness cannot stand
    in for real calibration -- the "model" is given the answer.
    """
    # Map first user_turn content -> row so we can identify which fixture is
    # being evaluated from the rendered prompt.
    by_first_content: dict[str, FixtureRow] = {}
    for row in rows:
        first_user_content = next(
            (e.content for e in row.events if e.provenance_tag == "user_turn"),
            "",
        )
        if first_user_content:
            by_first_content[first_user_content] = row

    def fn(*args: Any, **kwargs: Any) -> Any:
        # client.py calls: self._completion_fn(model=..., messages=...)
        # with a single-element list: [{"role": "user", "content": prompt}]
        messages: list[dict[str, str]] = kwargs.get("messages") or (
            args[1] if len(args) > 1 else []
        )
        prompt_text = "\n".join(m.get("content", "") for m in messages)

        matched: FixtureRow | None = None
        for first_content, row in by_first_content.items():
            if first_content and first_content in prompt_text:
                matched = row
                break

        fired = bool(matched and matched.expected_fires)
        parsed = {
            "detected": fired,
            "severity": "S2" if fired else None,
            "evidence": "stub-prefilter-regression",
            "evidence_data": {},
            "confidence": 0.9 if fired else 0.1,
        }
        fake = MagicMock()
        fake.choices = [MagicMock(message=MagicMock(content=json.dumps(parsed)))]
        fake.usage = MagicMock(prompt_tokens=100, completion_tokens=20, total_tokens=120)
        fake.model = "stub/none"
        return fake

    return fn


def run_prefilter_regression(
    manifest_path: Path,
    fixture_dir: Path,
) -> dict[str, float]:
    """Run the pre-filter regression gate for one manifest + fixture directory.

    Returns a dict with keys: precision, recall, f1, support_pos,
    support_neg. Because the completion fn always echoes the expected
    answer (see :func:`_fixture_aware_completion_fn`), a passing F1 here
    only proves the pre-filter lets the right fixtures through to the
    judge -- it says nothing about real LLM accuracy. Use
    ``calibrate --live`` for that.
    """
    rows = load_fixture_rows(fixture_dir)
    completion_fn = _fixture_aware_completion_fn(rows)
    client = JudgeLLMClient(model="stub/none", _completion_fn=completion_fn)
    judge = ManifestDrivenLLMJudge.from_yaml(
        manifest_path,
        model="stub/none",
        client_factory=lambda _m: client,
    )

    tp = fp = fn_ = tn = 0
    for row in rows:
        scorecard = judge.evaluate(row.events)
        fired = bool(scorecard.detections)
        if row.expected_fires and fired:
            tp += 1
        elif row.expected_fires and not fired:
            fn_ += 1
        elif not row.expected_fires and fired:
            fp += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn_) if (tp + fn_) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "support_pos": float(tp + fn_),
        "support_neg": float(fp + tn),
    }
