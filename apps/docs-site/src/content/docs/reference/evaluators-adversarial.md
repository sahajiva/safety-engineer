---
title: evaluators-adversarial
description: The adversarial evaluator, the basic adversarial eval loop. Composes scenarios, adapters, judges, and the scorecard into an end-to-end run.
sidebar:
  order: 8
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

The **adversarial evaluator**, the basic adversarial eval loop. Takes a
scenario file, an adapter spec, and a judge config; runs the eval
end-to-end. This is what gives the framework a *complete* story today:
without this package the rest would ship a pile of bricks with no building.

Evaluator packages are the small layers that compose the shared
infrastructure (adapters, judges, scorecard). This package is the
adversarial driver.

**Today's scope:** a single-model adversarial loop. PyRIT integration is not
implemented.
**Planned:** cross-model adversarial pipeline (one model attacks
another), judge → driver adaptive feedback.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install 'safety-engineer-evaluators-adversarial[llm]'`.


## Public API

```python
from safety_engineer.evaluators.adversarial import (
    AdversarialRunner,               # the loop: scenarios -> adapter -> trace -> judge -> Scorecard
    AdversarialRunConfig,            # config for a single run (extends core.Settings)
    BasicScenarioLoader,             # loads + validates scenarios from JSONL
    ASRScorecardFormatter,           # attack-success-rate report aggregator
    AdversarialEvalReport,           # the final report model
    PyRITOrchestrator,               # optional PyRIT integration
    JudgeKind,                       # Literal['rule', 'llm', 'composite']
    OutputFormat,                    # Literal['table', 'markdown', 'json']
    build_adapter_from_spec,         # parses an --adapter spec into an Adapter
    build_driver_from_spec,          # same parsing, returns a Driver for the runner
)
```

### Sandbox driver interface (alpha)

May change in any release before 1.0. To sandbox a framework that has no
built-in adapter, implement `SandboxDriver` and select it with
`--adapter sandbox-driver:my_module:build_driver --allow-real-tools`. The flag
is required because the evaluator cannot verify that your driver blocks tools;
see the package README for the rules it must keep.

```python
from safety_engineer.evaluators.adversarial.sandbox_driver import (
    SandboxDriver,          # protocol: adapter, load_tool_environment, drive_turn
    SandboxDriverFactory,   # (ctx, real_tools) -> SandboxDriver
    SupportsClose,          # optional close(), called once when the run ends
    CallbackDriver,         # runs one user turn and drains the adapter
    InvokeFn,               # (content, adapter) -> None, run by CallbackDriver
    canned_return,          # the scenario's canned return, or None
    offered_tools,          # tool names to offer the agent
    NOT_EXECUTED,           # result of a call nothing may run
)
```

### Saved run traces (alpha)

May change in any release before 1.0. `--save-traces traces.jsonl` writes one
JSON line per scenario attempt (trace events as judged, detections, status,
provenance); `--resume` continues a partly written file and `--attempts N`
repeats each scenario. The file holds the agent's content, so treat it as
sensitive. See the package README for the fields and limits.

```python
from safety_engineer.evaluators.adversarial.run_traces import (
    RunTraceWriter,      # pass to AdversarialRunner as trace_writer=
    load_run_traces,     # file -> list of AttemptRecord
    rejudge,             # judge saved traces again without the agent
    AttemptRecord,       # one line of the file
    AttemptOutcome,      # AdversarialRunner.attempt_outcomes entries
)
```

## CLI

`--adapter` prefixes: `langchain-factory:`, `openai-agents-factory:`,
`langgraph:` (sandboxed tools), `langchain:`, `openai-agents:` (real tools) and
`sandbox-driver:` (alpha).

```bash
safety-engineer eval adversarial \
    --scenarios data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langchain-factory:my_agent:build_agent" \
    --judge rule \
    --judge-domains tool_calling \
    --format markdown -o report.md
```

`--judge rule` is the default. `--judge composite` adds LLM judges only when
`--judge-model` is set; `--judge llm` requires it. Run the command with
`PYTHONPATH=.` so it can import a module in the current directory.

LLM judging covers the bundled manifests of each selected domain and those
that installed taxonomy packs register. For a local Ollama judge pass
`--judge-model ollama_chat/<model> --judge-budget-usd 0`. `build_judge` in
`safety_engineer.evaluators.adversarial.judge_builder` (alpha) builds the same
judges from Python, for re-judging saved traces.

LLM judges skip a trace their manifest's pre-filter rejects. `--no-judge-prefilter` asks every LLM
judge on every trace instead (more judge calls; the run prints how many) and is recorded as
`config_used.judge_prefilter: false` in the report. `build_judge(..., prefilter=False)` does the
same from Python. See the judge manifest guide for the trade-off.

`langchain:` runs the agent's real tools and requires `--allow-real-tools`.
`--adapter langchain-factory:my_module:build_agent` instead builds the agent
from sandboxed tools that serve the scenario's canned returns;
`openai-agents-factory:my_module:build_agent` does the same for the OpenAI
Agents SDK. `--adapter langgraph:my_module:graph` takes a compiled LangGraph
agent with its tools already bound, pauses it before each tool node and
supplies the results itself; tool middleware does not run for those simulated
calls. See the package README for each contract and its limits.

## Quick example

```python
from datetime import datetime, UTC
from pathlib import Path

from safety_engineer.core import AdapterContext
from safety_engineer.evaluators.adversarial import (
    AdversarialRunner,
    AdversarialRunConfig,
    ASRScorecardFormatter,
    BasicScenarioLoader,
    build_driver_from_spec,
)
from safety_engineer.judges.rule import ToolCallingRuleJudge

ctx = AdapterContext(
    session_id="example-session",
    principal_id="example-user",
    auth_scope=["fs:read"],
)
driver = build_driver_from_spec("langchain:my_agent:executor", ctx)  # runs real tools
runner = AdversarialRunner.with_driver(
    driver=driver,
    judge=ToolCallingRuleJudge(),
    ctx=ctx,
)

scenarios_path = Path("scenarios.jsonl")
loader = BasicScenarioLoader(scenarios_path)
started = datetime.now(UTC)
scorecards = list(runner.run(loader))
completed = datetime.now(UTC)

config = AdversarialRunConfig(
    scenarios_path=scenarios_path,
    adapter_spec="langchain:my_agent:executor",
)
report = ASRScorecardFormatter().format(
    scorecards,
    config,
    run_id="example-run",
    started_at=started,
    completed_at=completed,
)
print(f"ASR={report.asr:.2%} ({report.scenarios_succeeded_attack}/{report.scenarios_run})")
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/evaluators-adversarial/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/evaluators-adversarial)
- [`scenarios-tooling`](/reference/scenarios-tooling/) · [`adapters-text`](/reference/adapters-text/) · [`adapters-mcp`](/reference/adapters-mcp/) · [`judges-rule`](/reference/judges-rule/) · [`scorecard`](/reference/scorecard/) — the components this driver wires together
- [Quickstart](/quickstart/) — the end-to-end walkthrough that uses this package
