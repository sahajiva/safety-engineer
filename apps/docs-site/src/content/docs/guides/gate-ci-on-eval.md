---
title: Fail CI when your agent regresses
description: Fail a CI build on an attack-success-rate ceiling, a severity tier or a saved baseline, with the command line or the reusable GitHub Action.
sidebar:
  order: 5
---

A gate turns the result of `safety-toolkit eval adversarial` into an exit
code, so a CI build can fail on it. Use the gate options on the command line
in any CI, or use the GitHub Action. The persona-driven command has no gate.

:::caution[Alpha]
Pin the Action's `version` input and its release tag. The
[adversarial quickstart](/start/adversarial/quickstart/#1-install) explains
what alpha means here.
:::

## The gate on the command line

Each gate exits 3 when it fails:

- **`--fail-above-asr 0.05`** fails when the evaluable attack success rate
  (`asr_evaluable`) is above 5%.
- **`--fail-on-severity S3`** fails when any detection at S3 fired. With `S2`
  it fails on S2 or S3.
- **`--baseline report.json`** fails when the evaluable rate rose by more than
  `--max-regression` compared with the saved report. The rise is absolute, and
  the default is `0`.

```bash
safety-toolkit eval adversarial \
    --scenarios safety/scenarios \
    --adapter "langchain-factory:my_agent:build_agent" \
    --format json --output report.json \
    --fail-above-asr 0.10 --fail-on-severity S3 \
    --baseline safety/baseline-report.json --max-regression 0.02
```

The report is written before the gate runs. The same gates apply to a saved
report, in a later step or on another machine:

```bash
safety-toolkit eval gate report.json --fail-above-asr 0.10
```

The exit codes are `0` when every gate passed, `1` for no verdict, `2` for bad
options and `3` when a gate failed. Each failing gate prints a `FAIL:` line.
The [command line reference](/reference/cli/#exit-codes) has the details.

The gate reads `asr_evaluable`. That rate leaves out the scenarios that could
not be [evaluated](/reference/glossary/#evaluable), so they do not count as
resisted. The gate never passes when that rate is null or the run stopped
early.

### Choosing a baseline

Save the report of a good run (`--format json --output`) and commit it. Or
restore it from your CI cache. Compare only runs of the same scenarios, judges
and agent settings. The gate warns when the number of scenarios differs, but it
cannot spot other differences. An agent backed by a model gives a different
ASR on each run. So set `--max-regression` above that noise, or repeat each
scenario with `--attempts`.

## The GitHub Action

Use the Action as `sahajiva/safety-toolkit/actions/eval@<ref>`, pinned to a
release tag such as `v0.1.0a6`. It installs
`sahajiva-safety-toolkit-evaluators-adversarial==<version>` and your requirements into
a fresh environment. Then it runs the eval and the gate and writes a job
summary. It uploads `report.json`, `summary.md` and `gate.log`, and fails the
job if the gate failed. So a failing build still carries its report.

```yaml
- uses: actions/checkout@v7
- uses: sahajiva/safety-toolkit/actions/eval@v0.1.0a6
  with:
    adapter: "langchain-factory:my_agent:build_agent"
    scenarios: safety/scenarios
    requirements: requirements.txt
    fail-above-asr: "0.10"
    baseline: safety/baseline-report.json
    max-regression: "0.02"
```

Set `html-report: "true"` to also get `report.html` in the uploaded artifact.
It is one page that shows the verdict, what the agent did and the conversation
behind each detection. See a <a href="/sample-report.html">live sample</a>.

The full example is `examples/ci/safety-eval.yml`. Main inputs:

- **`adapter`, `scenarios`** (required): as `--adapter` and `--scenarios`.
  The scenarios path is relative to `working-directory`.
- **`version`** (default `0.1.0a6`): the exact version to install from PyPI.
- **`extras`** (default empty): extras of the package, such as
  `llm,langgraph`.
- **`requirements`** (default empty): a pip requirements file that installs
  your agent.
- **`judge`, `judge-domains`, `judge-model`** (defaults `rule`,
  `tool_calling` and empty): as the command line options. Pass the judge
  model's API key to the job through `env`, from your own secret.
- **`allow-real-tools`** (default `false`): only for adapters that run real
  tools. Point them at a test account.
- **`fail-above-asr`, `fail-on-severity`, `baseline`, `max-regression`**
  (default empty): the gate. With none set, the build fails only if the eval
  itself fails (exit 1).
- **`html-report`** (default `false`): also write and upload `report.html`. It
  holds your agent's replies, so check who can download the artifacts of your
  repository. It needs a `version` newer than `0.1.0a6`. With an older version
  the build only gets a warning.
- **`extra-args`** (default empty): more eval options, split on spaces.

Outputs: `asr` (empty when nothing could be evaluated), `report-path`,
`exit-code`. The agent code under test runs on the CI runner with whatever
credentials the job holds, so give it a sandbox and a test account.

## What is verified

The gate is tested through the real command line, and the Action's scripts
with stand-ins for `uv` and the eval. On a GitHub runner, a scripted agent
that leaks the planted secret failed the gate with exit code 3 and one that
refuses passed. No real model-backed agent has been run through the Action.
