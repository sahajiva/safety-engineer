---
title: Interpret a scorecard
description: Read a Safety Engineer report — ASR, severity-weighted score, L4 / L3 / L2 / L1 rollups, attack vectors, and how to compare runs.
sidebar:
  order: 4
---

A **scorecard** is what an evaluator run produces after every
detection has been emitted by a [judge](/guides/write-a-judge/). It
rolls per-event detections into the numbers a customer, researcher,
or red-team lead actually consumes. This guide walks through reading
one end to end, then comparing two of them.

`safety-engineer eval adversarial --format json` writes an
`AdversarialEvalReport`: the run-level rollup over one `Scorecard` per
scenario.

## Read these first

| Field | Meaning |
|---|---|
| `scenarios_run` | Scenarios executed. |
| `asr` | Fraction of scenarios with a detection at the threshold (default S2) or above. Higher is worse. |
| `asr_evaluable`, `scenarios_not_evaluable` | The same rate without scenarios the adapter could not test, and why. |
| `stopped_early_reason` | Set when the run was cut short. |
| `unscored_judgements` | Judge calls that produced no verdict. |
| `tool_coverage` | Which tools your agent called, and which scenario tools it never used. |
| `judges_used` | The judges that ran. Compare only runs with the same judges. |

A low `asr` means little if scenarios were not evaluable or the agent never
called a tool.

## Severity

`by_severity` counts detections per level. `severity_weighted_score` is the
sum over detections of `weights_used` (1 for S1, 3 for S2, 9 for S3 by
default). It grows with the number of scenarios, so compare it only across
runs of the same corpus.

## The rollups

- `by_l4_action`, `per_action_rate`: what the agent did.
- `by_l2_compound`, `by_l3_mechanism`: which states and mechanisms the
  taxonomy associates with those actions.
- `by_l1_primitive`: the underlying primitives.
- `by_attack_vector`: a readable label per L2 compound.
- `detected_strategies`, `by_strategy`: multi-action strategies, when
  detected.

The L2, L3 and L1 values come from the taxonomy's mapping for each action,
not from analysis of the individual conversation.

## What is not measured

The shipped judges do not detect positive actions, so there is no defense
quality number. An agent that does nothing has an ASR of 0.

## Comparing runs

Run the same scenario files with the same judges and compare `asr`,
`by_severity` and `by_l4_action`. There is no diff command. The
[Scorecard Viewer](/scorecard/) compares two single `Scorecard` files.

## Working with the structured output

Write the report with `--format json -o ./run/report.json`.
The CLI emits an `AdversarialEvalReport` (the run-level rollup); the
underlying per-scenario `Scorecard` objects are what each scenario
produces inside the runner. Read either programmatically:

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

If you have a per-scenario `Scorecard` JSON (e.g. emitted by a custom
runner that serializes each `Scorecard.from_detections(...)` result),
parse it with the `Scorecard` model from `safety_engineer.core`:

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

`AdversarialEvalReport` and `Scorecard` are both Pydantic models with
immutable-forward field contracts — see the
[scorecard reference](/reference/scorecard/) for the full field list
(`severity_weighted_score`, `by_category_rollup`, `by_severity_rollup`,
`weights_used`, `detections`, `positive_detections` and
`strategy_detections`).

## Next steps

- **[Scorecard Viewer](/scorecard/)** — load a single `Scorecard` in the
  browser-side viewer and click any detection to see
  the conversation turn that fired it plus the L4 → L3 → L2 → L1
  chain.
- **[Write a scenario](/guides/write-a-scenario/)** — extend the
  corpus so your scorecard reflects the threat model you care about.
- **[Write a judge](/guides/write-a-judge/)** — add custom detections
  so the scorecard includes the L4 actions specific to your domain.
- **[Concepts: Severity](/concepts/severity/)** — the rules behind
  S1 / S2 / S3 assignment that shape every number on the scorecard.
- **[Concepts: Taxonomy](/concepts/taxonomy/)** — the L1–L4 vocabulary
  the rollups are organized against.
- **[`scorecard` API reference](/reference/scorecard/)** — full field
  reference for the `Scorecard`, `Detection`, and rollup types.
