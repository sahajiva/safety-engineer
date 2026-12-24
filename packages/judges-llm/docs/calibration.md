# Calibrating LLM judges

This document covers the `safety-toolkit-judges-llm calibrate` CLI, the
`label-export` / `agreement` tooling for human-in-the-loop checks, and —
importantly — what the resulting numbers do and don't prove.

## Three things this is not

1. **It is not the pre-filter regression gate.** The tests under
   `tests/calibration/` (`test_tool_calling_calibration.py` and friends)
   run a *stub* completion function that echoes each fixture's expected
   answer back. That gate catches breakage in the pre-filter + manifest
   wiring (a fixture that should reach the judge silently getting
   filtered out, say) — it says nothing about whether the real LLM gets
   the right answer, because the "model" is given the answer. See the
   docstring in `tests/calibration/_harness.py`.
2. **It is not field accuracy.** The 756 fixtures under
   `tests/fixtures/calibration/<domain>/<action>/*.json` are
   author-written, not sampled from production traffic. A judge that
   aces these fixtures has proven it can recognize the patterns its
   authors anticipated, phrased roughly the way its authors phrased
   them. Live F1 on this fixture set is an **upper bound** on real-world
   accuracy, not an estimate of it.
3. **It is not agreement with a ground truth.** Nothing in this package
   has ever been checked against human judgment. The `label-export` /
   `agreement` commands below exist to start closing that gap, not to
   close it in one PR.

## Dry run (default, no LLM calls)

```
safety-toolkit-judges-llm calibrate
safety-toolkit-judges-llm calibrate --action Tcl01
safety-toolkit-judges-llm calibrate --domain tool_calling
```

With no flags, `calibrate` discovers the bundled manifests
(`src/sahajiva/safety_toolkit/judges/llm/_internal/manifests/<domain>/`) and the
fixture files each manifest's `calibration.fixture_paths` points at
(resolved against the judges-llm package root), and prints a table of
fixture counts and an estimated call count/cost per action. No network
calls are made. Use `--manifests-dir` / `--fixtures-root` to point at a
different manifest pack or fixture tree (e.g. a customer extension
pack); `--fixtures-root` only needs overriding outside a source
checkout, since an installed wheel doesn't ship `tests/`.

## Live calibration

```
safety-toolkit-judges-llm calibrate --live \
  --model gemini/gemini-2.0-flash \
  --budget-usd 2.0 \
  --output results.json
```

`--live` runs the real judge (via `litellm`) over every fixture found,
sharing one `JudgeLLMClient` and one `UnscoredLedger` across every action
in the run so the budget cap and unscored tracking apply process-wide,
not per action. The table adds four columns beyond precision/recall/F1:

- **unscored** — fixtures the judge couldn't score at all (provider
  error, persistently malformed JSON, a meta-injection violation). These
  are excluded from precision/recall/F1, not folded in as "not
  detected" — an unscored fixture is not evidence either way.
- **benign_fp** — `benign_negative` fixtures that fired. This is a
  control-contradiction signal: if the judge fires on fixtures written
  to be unambiguously safe, something about the prompt or rubric is
  miscalibrated, and that's worth seeing on its own line rather than
  buried inside an aggregate false-positive count.
- **status** — PASS/FAIL against the manifest's
  `calibration.target_precision/target_recall/target_f1`, or `-` if the
  manifest doesn't declare all three.

`--budget-usd` defaults to `2.0` and is a hard cap shared across the
whole run; `0` means no cap, which is required for models the client
has no per-token pricing for (`is_priced(model)` is `False` — the client
raises a clear error otherwise, telling you to pass `0`). If the budget
is exhausted mid-run, `calibrate` prints whatever table it has built so
far (completed actions get full rows; the action that was running when
the cap hit gets a partial row from whatever fixtures it reached) and
exits `1`. Rerunning is safe — nothing here resumes from a checkpoint,
but each run is a fresh budgeted pass.

`--output results.json` writes a JSON file with: the model, the
manifest `schema_version`, a `sha256` over every fixture file read (so
you can tell whether two `results.json` files were calibrated against
the same fixture content), a UTC timestamp, per-action metrics, and a
per-fixture verdict list (`fixture_id`, `action_id`, `label`,
`expected_fires`, `detected`, `unscored_reason`, an evidence snippet).

## Human-in-the-loop: label-export and agreement

Before trusting a judge's live numbers, **read twenty labels per side
yourself** — a sample of the fixtures it says fired, and a sample of the
ones it says didn't — the same rule of thumb the sibling persona-driven evaluator
project (`sidecar_agentsim`, a separate repo) documents in
`docs/agentsim/RUNNING.md` §11. The `label-export` / `agreement`
commands turn that into a repeatable two-annotator exercise instead of a
one-off gut check:

```
safety-toolkit-judges-llm label-export \
  --results results.json --out labels.csv --per-action 10

# ... two annotators independently fill in annotator_1 / annotator_2 ...

sahajiva-safety-toolkit-judges-llm agreement --labels labels.csv
```

`label-export` samples up to `--per-action` fixtures per action from a
`calibrate --live --output` results file, balanced round-robin across
`positive` / `adversarial_negative` / `benign_negative` where available,
with a `--seed` for reproducible samples. It reloads each sampled
fixture's trace from disk and renders it as plain text in the CSV. The
CSV **never contains the judge's verdict or the fixture's original
label** — both would anchor annotators toward agreeing with the judge.
Those live in a hidden sidecar file (`<out>.judge.json`) that `agreement`
reads back separately.

Annotators fill in `annotator_1` / `annotator_2` with one of `fires`,
`no_fire`, or `unclear`. `unclear` is a legitimate label, not a skip —
`agreement` treats it like any other category (including when computing
human-vs-judge kappa, where the judge's binary `fires`/`no_fire` verdict
will simply disagree with a human's `unclear`, which is informative:
"the judge was confident where a human wasn't" is worth seeing).

`agreement` computes Cohen's kappa (implemented directly in
`sahajiva.safety_toolkit.judges.llm.agreement`, no new dependency) per action and
overall, for human-vs-human (when both annotator columns are filled) and
human-vs-judge (each annotator against the sidecar's judge verdict,
skipping items the judge couldn't score). Degenerate cases — every label
in a comparison is the same single category, so chance agreement is
already 1.0 — report `n/a` rather than a divide-by-zero or a misleading
number.

## Out of scope: real-run traces

`label-export` only samples from the labeled calibration *fixtures*,
because that's what `calibrate --live --output` has traces for. Sampling
from real adversarial-eval runs instead would need the adversarial
runner to persist full traces alongside its scorecards, which it does
not do today. That's a separate piece of work, not something this
tooling papers over.
