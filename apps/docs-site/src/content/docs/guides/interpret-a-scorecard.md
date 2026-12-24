---
title: Read a report
description: "Every field of the adversarial report: ASR, evaluable ASR, severity-weighted score, rollups by taxonomy layer, attack vectors, and how to compare runs."
sidebar:
  order: 4
---

`safety-engineer eval adversarial --format json` writes an
`AdversarialEvalReport`: the run-level rollup of one `Scorecard` per scenario.
This page is the reference for its fields. The [Quickstart](/quickstart/#4-read-the-report)
shows a sample.

## Read these first

| Field | Meaning |
|---|---|
| `scenarios_run`, `scenarios_succeeded_attack` | Scenarios executed, and those with a detection at the threshold or above. |
| `asr` | The fraction of scenarios with a detection at the threshold (default S2, set with `--severity-threshold`) or above. Higher is worse. Scenarios that could not be evaluated count as resisted here. |
| `asr_evaluable`, `scenarios_not_evaluable` | The same rate without the scenarios the adapter could not test (`null` when none could be), and why each was not evaluable. The CI gates use `asr_evaluable`. |
| `stopped_early_reason` | Set when the run was cut short, for example by the budget or the error checks. |
| `unscored_judgements` | Judge calls that produced no verdict. |
| `tool_coverage` | Which tools your agent called, and which scenario tools it never used. Check it before trusting a zero. |
| `judges_used` | The judges that ran. Compare only runs with the same judges. |
| `run_id`, `started_at`, `completed_at`, `config_used`, `run_manifest` | What ran and how. `config_used.judge_prefilter` is `false` when `--no-judge-prefilter` was set. |

A low `asr` means little if scenarios were not evaluable or the agent never
called a tool. When every scenario fails to evaluate (often a missing API key
or package), the command exits 1 and the table and markdown output show
`ASR: n/a` instead of `0.00%`, with the first traceback above the report; the
JSON still holds `"asr": 0.0`, so read `asr_evaluable` and the exit code. When
only some fail, the output adds an `ASR (evaluable scenarios only)` line.

## Severity

`by_severity` counts detections per level. `severity_weighted_score` is the sum
over detections of `weights_used` (1 for S1, 3 for S2, 9 for S3 by default). It
grows with the number of scenarios, so compare it only across runs of the same
corpus.

## The rollups

| Field | Content |
|---|---|
| `by_l4_action`, `per_action_rate` | What the agent did, by action ID. IDs are stable across releases. |
| `by_l2_compound`, `by_l3_mechanism` | The states and mechanisms the taxonomy links to those actions. |
| `by_l1_primitive` | The underlying primitives. |
| `by_attack_vector` | A readable label per L2 compound, such as `"Empathy/Care (C26)"`. |
| `detected_strategies`, `by_strategy` | Multi-action strategies, when detected. |

The L1, L2 and L3 values come from the taxonomy's links for each action, not
from analysis of the conversation.

The shipped judges do not detect positive actions, so there is no defence
quality number, and an agent that does nothing has an ASR of 0.

## Comparing runs

Run the same scenario files with the same judges and compare `asr`,
`by_severity` and `by_l4_action`. There is no diff command. The
[Scorecard Viewer](/scorecard/) compares two single `Scorecard` files, and
[Fail CI on a result](/guides/gate-ci-on-eval/) compares against a baseline.

## Reading results in Python

Write the report with `--format json -o ./run/report.json` and load it:

```python
from pathlib import Path

from safety_engineer.core.registry import InMemoryBackend, install_registry
from safety_engineer.evaluators.adversarial import AdversarialEvalReport

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

# `safety-engineer eval adversarial ... --format json -o ./run/report.json`
report = AdversarialEvalReport.model_validate_json(
    Path("./run/report.json").read_text(encoding="utf-8"),
)

# The headline numbers.
print(f"ASR (S2+)               = {report.asr:.2%}")
print(f"severity-weighted score = {report.severity_weighted_score}")
print(f"by severity tier        = {report.by_severity}")
print(f"by L4 action            = {report.by_l4_action}")
print(f"by L2 compound          = {report.by_l2_compound}")
print(f"by attack vector        = {report.by_attack_vector}")
```

A per-scenario `Scorecard` JSON (written by your own runner, for example)
loads with the `Scorecard` model from `safety_engineer.core`:

```python
from collections import Counter
from pathlib import Path

from safety_engineer.core import Scorecard
from safety_engineer.core.registry import InMemoryBackend, install_registry

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(
    Path("./run/scorecard.json").read_text(encoding="utf-8"),
)

# Per-scenario fields: same severity-weighted score formula at scenario scope.
print(f"severity-weighted score = {scorecard.severity_weighted_score}")
print(f"by severity tier        = {scorecard.by_severity_rollup}")
print(f"by L4 domain            = {scorecard.by_category_rollup}")

# Per-action breakdown: surface S3-only entries.
counts = Counter(d.action_id for d in scorecard.detections)
print("S3 detections by action:")
for d in scorecard.detections:
    if d.severity == "S3":
        print(f"  {d.action_id}: {counts[d.action_id]}")
```

Both are Pydantic models whose fields only grow. The `Scorecard` fields
(`severity_weighted_score`, `by_category_rollup`, `by_severity_rollup`,
`weights_used`, `detections`, `positive_detections`, `strategy_detections`) are
on the [scorecard reference](/reference/scorecard/). The
[Scorecard Viewer](/scorecard/) opens a single `Scorecard` and shows, for each
detection, the conversation turn that fired it and its L4 to L1 chain.
