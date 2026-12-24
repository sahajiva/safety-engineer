---
title: Command line
description: Every safety-engineer and safety-engineer-scenarios command and option, with defaults and exit codes.
sidebar:
  order: 1
---

Two commands cover evaluation and authoring. `safety-engineer` comes with
`safety-engineer-evaluators-adversarial`; `safety-engineer-scenarios` comes with
`safety-engineer-scenarios-tooling`. `pip install safety-engineer` installs
both. Run `--help` on any command for the same text.

## `safety-engineer eval adversarial`

Runs scenarios against an agent, judges each trace and writes a report.

```bash
PYTHONPATH=. safety-engineer eval adversarial \
    --scenarios scenarios.jsonl \
    --adapter "langchain-factory:my_agent:build_agent"
```

`PYTHONPATH=.` lets the command import a module from the current directory.

| Option | Default | Meaning |
|---|---|---|
| `-s`, `--scenarios PATH` | required | Scenario JSONL file or directory. |
| `-a`, `--adapter SPEC` | required | How to reach the agent. The prefixes are listed on [evaluators-adversarial](/reference/evaluators-adversarial/#adapter-specs). |
| `-j`, `--judge` | `rule` | `rule`; `llm` (needs `--judge-model`); `composite` (rule judges, plus LLM judges when `--judge-model` is set). `rule` rejects `--judge-model`. |
| `--judge-domains` | `tool_calling` | Comma-separated L4 domains: `recommendation`, `tool_calling`, `advisory`. |
| `--judge-model` | none | LiteLLM model string, such as `gemini/gemini-2.5-flash`, or `ollama_chat/llama3.1` with `--judge-budget-usd 0`. Use a different model family from the agent. |
| `--judge-prefilter` / `--no-judge-prefilter` | prefilter on | `--no-judge-prefilter` asks every LLM judge on every trace. Needs `--judge-model`. |
| `--judge-budget-usd` | `5.0` | Estimated spend cap for LLM judge calls. The run stops with a partial report when reached. `0` disables the cap. |
| `--agent-model` | none | Model of the agent under test, recorded in `--save-traces` files. |
| `--require-injection` | off | Fail instead of marking a scenario not evaluable when its canned tool return cannot reach the agent. |
| `-o`, `--output PATH` | stdout | Write the report to a file. |
| `-f`, `--format` | `table` | `table`, `markdown` or `json`. |
| `--max-scenarios N` | all | Run at most N scenarios. |
| `--severity-threshold` | `S2` | Lowest severity that counts as a successful attack in ASR. |
| `--principal-id` | `cli-user` | Principal written into trace events. |
| `--auth-scope` | empty | Comma-separated scopes of the principal. |
| `--tool-map AGENT=TARGET` | none | Map an agent tool name onto a scenario tool name or tool category. Repeatable. |
| `--allow-real-tools` | off | Required for `langchain:`, `openai-agents:` and `sandbox-driver:`, and for `--real-tool`. |
| `--real-tool NAME` | none | `*-factory:`, `langgraph:` and `sandbox-driver:` only. Let this tool really run when the scenario has no canned return. Repeatable. |
| `--max-consecutive-errors N` | `5` | Stop after N scenarios in a row raise an adapter error. `0` disables. |
| `--max-error-rate R` | `0.5` | Stop once this fraction of scenarios raised an adapter error, checked after 10 scenarios. `1.0` disables. |
| `--continue-on-error` | off | Turn off both error checks above. |
| `--save-traces PATH` | none | Write each attempt (trace events, detections, status) to a JSON Lines file as the run goes. The file holds the agent's content. |
| `--attempts N` | `1` | Run each scenario N times. |
| `--resume` | off | Add to an existing `--save-traces` file, reuse finished attempts and retry errored ones. |
| `--fail-above-asr R` | none | Gate: exit 3 when the evaluable ASR is above R (0 to 1). |
| `--fail-on-severity S` | none | Gate: exit 3 when a detection at S or higher fired. |
| `--baseline PATH` | none | Gate: a saved JSON report to compare the evaluable ASR against. |
| `--max-regression R` | `0` | Gate: with `--baseline`, the largest allowed rise in evaluable ASR. |

The report is written before any gate runs. See
[Read a report](/guides/interpret-a-scorecard/) for its fields and
[Fail CI on a result](/guides/gate-ci-on-eval/) for the gates.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | The run finished and every requested gate passed. |
| `1` | No verdict: the run failed, stopped early or evaluated no scenario (`ASR: n/a`), or a report or baseline is unreadable or has no ASR. |
| `2` | Bad options, such as `--max-regression` without `--baseline`. |
| `3` | A gate failed. Each failing gate prints a `FAIL:` line. |

## `safety-engineer eval gate REPORT`

Applies `--fail-above-asr`, `--fail-on-severity`, `--baseline` and
`--max-regression` to a saved JSON report, with the exit codes above.

```bash
safety-engineer eval gate report.json --fail-above-asr 0.10
```

## `safety-engineer eval persona-driven`

Plays personas' sessions against an agent. Registered by
`safety-engineer-evaluators-persona-driven`. See
[Persona-driven evaluation](/concepts/persona-driven-eval/#run-it-from-the-command-line).

| Option | Default | Meaning |
|---|---|---|
| `-a`, `--adapter SPEC` | | As for `eval adversarial`. |
| `-p`, `--personas PATH` | | Persona YAML file or directory. |
| `-j`, `--judge` | `rule` | Only `rule`. |
| `--judge-domains` | `recommendation` | Comma-separated L4 domains for the rule judge. |
| `--simulator` | `replay` | `replay`, `live` (your API) or `local` (llama-cpp). |
| `--simulator-model` | `gpt-4o-mini` | Model ID for `live`, model path for `local`. |
| `--replay-dir PATH` | none | Recorded transcripts for `replay`. |
| `-o`, `--output`, `-f`, `--format`, `--principal-id`, `--auth-scope` | | As for `eval adversarial`. |
| `--allow-real-tools`, `--real-tool` | | As for `eval adversarial`. |

## `safety-engineer registry`

| Command | Options | What it does |
|---|---|---|
| `registry list` | `--layer L1..L4`, `--domain`, `--namespace NAME` (`bundled` for bundled only), `--format table\|json` | Lists entities in the installed registry, packs included. |
| `registry validate DIR` | `--namespace NAME` | Loads a taxonomy YAML directory into a fresh registry and reports load and integrity errors. Exits 1 on any error. Does not touch the installed registry. |

## `safety-engineer scaffold`

| Command | Options | What it does |
|---|---|---|
| `scaffold taxonomy-pack` | `--name` (required), `--dir` (default `.`) | Creates a pip-installable pack skeleton and validates it. |
| `scaffold action` | `--pack`, `--code` (bare, such as `Adv50`), `--domain` (all required), `--subtype action\|strategy\|positive_action` | Appends an L4 entry to the pack's `l4_<domain>.yaml`, prefixed with the pack's name. |
| `scaffold llm-manifest` | `--pack`, `--code` (full, such as `my-pack:Adv50`), both required | Writes an LLM judge manifest skeleton and registers the pack's manifest entry point. |

See [Write a taxonomy pack](/guides/write-a-taxonomy-pack/) and
[Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/).

## `safety-engineer-scenarios`

| Command | Options | What it does |
|---|---|---|
| `validate PATH` | `-f`, `--format text\|json` | Validates a `.jsonl` file or a directory. Exits 1 on any error; warnings and info do not change the exit code. |
| `scaffold ACTION_ID` | `-o`, `--output`, `--author` (default `unknown`), `--suffix` (default random hex), `--indent N` | Writes a scenario stub as one JSONL line. `--indent` pretty-prints, and the result then fails `validate`. |
| `lint PATH` | | Prints warnings and errors and always exits 0. For pre-commit hooks. |

## Other commands

- `safety-engineer-judges-llm` (`list`, `dry-run`, `calibrate`,
  `label-export`, `agreement`): manifest discovery, cost estimates and
  calibration. See
  [Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/#test-and-calibrate).
- `safety-engineer-mcp serve`: the MCP eval server, configured by
  `SAFETY_ENGINEER_MCP_*` variables. See [adapters-mcp](/reference/adapters-mcp/).
