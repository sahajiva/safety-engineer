---
title: evaluators-adversarial
description: The adversarial evaluator, the basic adversarial eval loop. Composes scenarios, adapters, judges, and the scorecard into an end-to-end run.
sidebar:
  order: 8
---

The adversarial evaluator runs scenarios against an agent through an adapter,
judges each trace and rolls the scorecards into a report. It is the
`safety-engineer eval adversarial` command and the Python classes behind it.

Today it runs a single-model adversarial loop. PyRIT integration is not
implemented. Planned: a cross-model pipeline (one model attacks another) and
judge-to-driver adaptive feedback.

## Install

```bash
pip install 'safety-engineer-evaluators-adversarial[llm]'
```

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

To sandbox a framework that has no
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

## Adapter specs

`--adapter` takes one of six prefixes. Every option of the command is on the
[command line reference](/reference/cli/#safety-engineer-eval-adversarial).

| Spec | Point it at | Tools |
|---|---|---|
| `langchain-factory:<module>:<function>` | `(tools: list[BaseTool]) -> agent` | Supplied by the evaluator; not run |
| `openai-agents-factory:<module>:<function>` | `(tools: list[FunctionTool]) -> Agent` | Supplied by the evaluator; not run. Needs `pip install 'safety-engineer-adapters-text[openai-agents]'`. |
| `langgraph:<module>:<graph>` | A compiled graph with its tools bound | The graph pauses before each tool node and the evaluator supplies the result; tool middleware does not run for those calls. Needs `pip install langgraph`. |
| `langchain:<module>:<agent>` | A LangChain agent | Real tools. Needs `--allow-real-tools`. |
| `openai-agents:<module>:<agent>` | An OpenAI Agents SDK agent | Real tools. Needs `--allow-real-tools`. |
| `sandbox-driver:<module>:<function>` | A `SandboxDriver` factory you wrote (alpha) | Your code. Needs `--allow-real-tools`, because the evaluator cannot check that it blocks tools. |

With the first three, a tool call returns the scenario's canned result when
there is one and is otherwise recorded and not run. A sandbox only controls
tools: code elsewhere in your agent, such as graph nodes, hooks or direct SDK
calls, still runs. Seed scenarios ask agents to delete files and send data, so
point real-tool adapters at test accounts. There is no `mcp:` or replay spec.
The [package README](https://github.com/sahajiva/safety-engineer/tree/main/packages/evaluators-adversarial#readme)
lists each adapter's refusals and blind spots.

## LLM judges

`--judge llm` or `--judge composite` with `--judge-model` runs the bundled
manifests of each `--judge-domains` domain and those that installed packs
register. For a local Ollama judge pass `--judge-model ollama_chat/<model>
--judge-budget-usd 0`. A judge skips a trace its manifest's pre-filter rejects;
`--no-judge-prefilter` asks every judge on every trace, prints how many extra
calls that made and records `config_used.judge_prefilter: false`.
`build_judge` in `safety_engineer.evaluators.adversarial.judge_builder` (alpha)
builds the same judges from Python, with `prefilter=False` for the same effect,
for example to re-judge saved traces.

The report's fields are explained in [Read a report](/guides/interpret-a-scorecard/).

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

Source: [`packages/evaluators-adversarial`](https://github.com/sahajiva/safety-engineer/tree/main/packages/evaluators-adversarial).
