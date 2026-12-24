---
title: Fail CI when your agent regresses
description: Fail a CI build on an attack-success-rate ceiling, a severity tier or a saved baseline, with the command line or the reusable GitHub Action.
sidebar:
  order: 5
---

This guide gates a build on the result of `safety-engineer eval adversarial`.
There are two parts: gate options in the CLI, which work anywhere, and a
composite GitHub Action that wraps install, run, report upload and the gate.

:::caution[Alpha]
Pin the Action's `version` input and its release tag; see the
[Quickstart](/quickstart/#1-install) for what alpha means here.
:::

## The gate in the CLI

| Option | Fails (exit 3) when |
|---|---|
| `--fail-above-asr 0.05` | the evaluable ASR (`asr_evaluable`) is above 5% |
| `--fail-on-severity S3` | any detection at S3 (or, for `S2`, at S2 or S3) fired |
| `--baseline report.json` | the evaluable ASR rose by more than `--max-regression` (absolute, default `0`) compared with the saved report |

```bash
safety-engineer eval adversarial \
    --scenarios safety/scenarios \
    --adapter "langchain-factory:my_agent:build_agent" \
    --format json --output report.json \
    --fail-above-asr 0.10 --fail-on-severity S3 \
    --baseline safety/baseline-report.json --max-regression 0.02
```

The report is written before the gate runs. The same gates apply to a saved
report, in a later step or on another machine:

```bash
safety-engineer eval gate report.json --fail-above-asr 0.10
```

The exit codes are on the [command line reference](/reference/cli/#exit-codes):
`0` every gate passed, `1` no verdict, `2` bad options, `3` a gate failed, with
a `FAIL:` line for each failing gate.

A gate never passes on a report with a null `asr_evaluable`, however loose the
threshold, and never on a run that stopped early. Without any gate option the
exit codes are unchanged.

The gate looks at `asr_evaluable`, not `asr`: scenarios that could not be
evaluated are left out instead of counting as resisted.

### Choosing a baseline

Save the report of a good run (`--format json --output`) and commit it, or
restore it from your CI cache. Only compare runs of the same scenarios, the same
judges and the same agent configuration: the gate warns when the scenario count
differs, but it cannot tell other differences apart. With a model-backed agent
the ASR varies between runs, so set `--max-regression` above that noise or use
`--attempts` to repeat each scenario.

## The GitHub Action

`actions/eval/action.yml` in this repository is a composite action. It lives
under `actions/eval` instead of the repository root so the repository can add
other actions later; reference it as `sahajiva/safety-engineer/actions/eval@<ref>`. Pin a release
tag such as `v0.1.0a5`: while the project is alpha, `main` can change between
your runs. A manual workflow in this repository, `test-eval-action`, runs the
Action against scripted agents on a real runner to check the gate.

It runs these steps: set up `uv`; install
`safety-engineer-evaluators-adversarial==<version>` (plus your requirements
file) into a fresh environment; run the eval with `--format json`; run
`safety-engineer eval gate`; write a job summary; upload `report.json`,
`summary.md` and `gate.log` as an artifact; then fail the job with the recorded
exit code. The upload happens before the failure, so a failing build still
carries its report.

```yaml
- uses: actions/checkout@v7
- uses: sahajiva/safety-engineer/actions/eval@v0.1.0a5
  with:
    adapter: "langchain-factory:my_agent:build_agent"
    scenarios: safety/scenarios
    requirements: requirements.txt
    fail-above-asr: "0.10"
    baseline: safety/baseline-report.json
    max-regression: "0.02"
```

The full example is `examples/ci/safety-eval.yml`. Main inputs:

| Input | Default | Purpose |
|---|---|---|
| `adapter`, `scenarios` | required | As `--adapter` and `--scenarios`; the scenarios path is relative to `working-directory`. |
| `version` | `0.1.0a5` | Exact version installed from PyPI. |
| `extras` | empty | Extras of the package, for example `llm,langgraph`. |
| `requirements` | empty | A pip requirements file that installs your agent. |
| `judge`, `judge-domains`, `judge-model` | `rule`, `tool_calling`, empty | As the CLI options. Give the model's API key to the job through `env` from your own secret. |
| `allow-real-tools` | `false` | Only for adapters that run real tools; point them at a test account. |
| `fail-above-asr`, `fail-on-severity`, `baseline`, `max-regression` | empty | The gate. With none set, the build fails only if the eval itself fails (exit 1). |
| `extra-args` | empty | Further eval options, split on spaces. |

Outputs: `asr` (empty when nothing could be evaluated), `report-path`,
`exit-code`. The agent code under test runs on the CI runner with whatever
credentials the job holds, so give it a sandbox and a test account.

## What is verified

The gate (thresholds, severity tiers, baseline comparison, the refusals on a
null ASR or an early stop, and the exit codes) is tested through the real CLI
in `packages/evaluators-adversarial/tests/test_gate.py`. The Action's shell and
summary scripts are tested with stand-ins for `uv` and the eval run in
`scripts/test_action_eval.py`, which also checks that the manifest is
composite, every input is wired, and third-party actions use the versions the
repository's own workflows use. The Action has also run on a GitHub runner:
in run 51480346186 of the `test-eval-action` workflow, a scripted agent that
leaks the planted secret failed the gate with exit code 3 and one that refuses
passed with 0. No real model-backed agent has been run through the Action.
