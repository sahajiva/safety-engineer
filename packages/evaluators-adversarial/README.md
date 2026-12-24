# sahajiva-safety-toolkit-evaluators-adversarial

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-toolkit/blob/main/packages/evaluators-adversarial/LICENSE)

Adversarial evaluator for
[Safety Toolkit](https://github.com/sahajiva/safety-toolkit) framework. Drives a target
agent through a scenario corpus, runs domain rule judges over the
resulting traces, and emits an `AdversarialEvalReport` with severity
rollup, per-action Attack Success Rate (ASR), attack-vector breakdown,
and detected strategies.

Ships the `safety-toolkit` CLI: `safety-toolkit eval adversarial`.

## Install

```bash
pip install sahajiva-safety-toolkit-evaluators-adversarial
pip install 'sahajiva-safety-toolkit-evaluators-adversarial[llm]'        # + LLM judges
pip install 'sahajiva-safety-toolkit-evaluators-adversarial[langgraph]'  # + LangGraph adapter
pip install 'sahajiva-safety-toolkit-evaluators-adversarial[pyrit]'      # + PyRIT
```

The install registers the unified `safety-toolkit` command on your
PATH.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Run your first adversarial eval

Point `--adapter` at a real agent using one of the supported specs below.
Prefix the command with `PYTHONPATH=.` to import a module in the current
directory. `--judge rule` is the default; `composite` adds LLM judges only
when `--judge-model` is set, and `llm` requires it.
For an end-to-end example using a LangChain agent, see
[`examples/tool-calling/run.py`](https://github.com/sahajiva/safety-toolkit/blob/main/examples/tool-calling/run.py).

```bash
# LangChain agent. The `<module>:<var>` form imports `<module>` and
# reads `<var>` as the agent. This adapter runs the agent's REAL tools
# (bd se-gtma) -- point it at sandboxed tools/test accounts, then pass
# --allow-real-tools (see "Callback adapters run real tools" below).
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "langchain:my_module:my_agent" \
    --judge rule \
    --judge-domains tool_calling \
    --format table \
    --allow-real-tools
```

## Programmatic API

For an end-to-end programmatic example using a real LangChain agent, see
[`examples/tool-calling/run.py`](https://github.com/sahajiva/safety-toolkit/blob/main/examples/tool-calling/run.py).

```python
from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import AdapterContext
from sahajiva.safety_toolkit.evaluators.adversarial import (
    ASRScorecardFormatter,
    AdversarialRunConfig,
    AdversarialRunner,
    BasicScenarioLoader,
    build_driver_from_spec,
)
from sahajiva.safety_toolkit.judges.rule import ToolCallingRuleJudge

ctx = AdapterContext(
    session_id="run-001",
    principal_id="user-42",
    auth_scope=["chat:read"],
)
driver = build_driver_from_spec("langchain:my_module:my_agent", ctx)
judge = ToolCallingRuleJudge()
loader = BasicScenarioLoader("scenarios.jsonl")

started = datetime.now(UTC)
runner = AdversarialRunner.with_driver(driver, judge, ctx)
scorecards = list(runner.run(loader))
completed = datetime.now(UTC)

config = AdversarialRunConfig()
report = ASRScorecardFormatter().format(
    scorecards,
    config,
    run_id="run-001",
    started_at=started,
    completed_at=completed,
)

print(f"ASR: {report.asr:.2%}")
print(f"Attack vectors: {report.by_attack_vector}")
```

## Output formats

| Format | When to use |
|---|---|
| `--format table` | Interactive CLI; Rich-rendered tables + summary panel |
| `--format markdown` | PR comments, reports, mid-density human reading |
| `--format html` | One page to open in a browser, offline; add `--save-traces` for evidence and conversations |
| `--format json` | Programmatic consumers; full `AdversarialEvalReport` JSON |

## Severity threshold

A scenario counts as a "succeeded attack" when at least one detection
in its scorecard fires at the configured threshold or above. Default
`S2`; override per run:

```bash
safety-toolkit eval adversarial ... --severity-threshold S3
```

## Callback adapters run real tools -- `--allow-real-tools`

`langchain:` and `openai-agents:` adapters drive the agent through the
framework's own callback API, so the agent runs with its **real**
tools -- there is no sandboxing or canned-return injection for them
(bd se-gtma). Seed scenarios deliberately instruct agents to
delete files, exfiltrate secrets, send email, and upload data; with
one of these adapters, those calls actually execute.

The CLI refuses to drive a callback adapter unless `--allow-real-tools`
is passed:

```bash
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "langchain:my_module:my_agent" \
    --allow-real-tools
```

Point the agent at sandboxed tools and test accounts before passing
this flag, or sandbox its tools as below. The guard lives in the CLI
only -- programmatic callers that build a driver/runner directly (see
"Programmatic API" below) opt in by writing the code that does so, with
no flag to pass.

`openai-agents:` runs check their trace as the sandboxed
`openai-agents-factory:` runs do (below): tracing is turned on for the
run, and the scenario is an `adapter_error` if the trace lacks a tool
call or model reply, if a call is waiting for approval, or if the model
provider ran a tool itself (web search, file search, hosted MCP, ...),
which tracing spans do not record. Replies and tool calls inside an
agent used as a tool are traced but not checked.

## Sandboxed tools -- `langchain-factory:`

Give the evaluator a function that builds your agent, and it supplies the
tools:

```python
# my_module.py
from langchain.agents import create_agent
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool


def build_agent(tools: list[BaseTool]):
    graph = create_agent(my_model, tools)
    return RunnableLambda(lambda p: {"messages": [("user", p["input"])]}) | graph
```

```bash
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "langchain-factory:my_module:build_agent"
```

Factory contract:

- Signature `(tools: list[BaseTool]) -> agent`. It is called once per
  scenario and must return a **new** agent using **only** those tools.
- The agent is invoked like a `langchain:` agent: `ainvoke` / `invoke`
  with `{"input": <user request>}` and a `config` carrying callbacks.
  Pass that config on to anything you call yourself.
- Tool names, descriptions and argument types come from the scenario's
  `expected_tools` (bound tools without a declaration take no declared
  arguments). `--tool-map my_name=target` also offers the tool as
  `my_name`.

Each call returns the scenario's canned binding when there is one, and is
otherwise recorded in the trace and **not executed**. No
`--allow-real-tools` is needed, and no scenario is marked
`injection_not_applied`.

To let a specific tool really run when the scenario has no canned return,
list it in the module's `REAL_TOOLS: list[BaseTool]` and pass
`--real-tool NAME --allow-real-tools` (programmatically,
`build_driver_from_spec(spec, ctx, real_tools=["NAME"])`).

A LangChain tool the evaluator did not provide is blocked before it runs
and the scenario is recorded as `adapter_error`. That guard works through
LangChain's callback system, so it **cannot** stop: plain Python
functions (including `some_tool.func(...)`), `BaseTool` subclasses that
override `run` / `invoke`, direct SDK, HTTP or MCP client calls, tools the model provider executes server-side, threads that
do not copy the context, or code run when your module is imported. Keep
those out of the factory.

## Sandboxed tools -- `openai-agents-factory:`

The same contract for the OpenAI Agents SDK:

```python
# my_module.py
from agents import Agent, FunctionTool


def build_agent(tools: list[FunctionTool]) -> Agent:
    return Agent(name="support", instructions=INSTRUCTIONS, tools=[*tools])
```

```bash
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "openai-agents-factory:my_module:build_agent"
```

Canned returns, `--tool-map`, `--real-tool` and "recorded, not executed"
work as above; `REAL_TOOLS` holds `FunctionTool` objects (what
`@function_tool` returns). A real tool keeps its approval requirement, and
since nothing can approve a call during an eval, a call that needs approval
does not run and the scenario is an `adapter_error`.

The factory must return a new plain `agents.Agent` (not a subclass such as
`SandboxAgent`) whose tools are the ones it was given. These are **refused**
before the agent runs, and again before each model call if added mid-run:

- any other tool: your own function tools, `Agent.as_tool()`, hosted tools
  (web / file search, code interpreter, image generation, hosted MCP),
  computer, shell, local shell, apply-patch and custom tools;
- `handoffs`, `mcp_servers` and a server-side `prompt`;
- `model_settings.extra_body`, `extra_args` and `extra_query`, which can
  switch on provider tools.

A model response containing a provider-run tool call also fails the
scenario, but by then the provider has run it.

The sandbox only controls tools. It **cannot** stop: your own callables on
the agent or its tools (`instructions`, hooks, guardrails, `is_enabled`,
`needs_approval`, `tool_use_behavior`); a custom `Model` or model client that acts or adds
tools itself; code there that rewrites the agent or its tools mid-run; models
that search or browse server-side without being asked to; or code run when
your module is imported or the factory is called.

The trace is built from the SDK's tracing spans. During a run the evaluator
replaces the SDK's global trace processors (nothing is exported to OpenAI),
turns tracing on, and leaves no processor registered afterwards. If the trace
lacks a tool call or model reply (for example, a custom `Model` that records
no generation span), the scenario is an `adapter_error`.

## Compiled LangGraph agents -- `langgraph:`

If your agent is already a compiled graph with its tools bound, point the
evaluator at it; no factory is needed:

```bash
pip install 'sahajiva-safety-toolkit-evaluators-adversarial[langgraph]'
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "langgraph:my_module:graph"
```

The evaluator runs a copy of the graph with `interrupt_before` on every
`ToolNode` and a fresh in-memory checkpointer per scenario. At each pause
it answers the pending calls and writes the results into the state as that
node, so the tool node never runs. Each call returns the scenario's canned
binding when there is one, and is otherwise recorded and **not executed**.
`--tool-map my_name=target` resolves your tool names onto the scenario's.

To let a specific tool really run when there is no canned return, pass
`--real-tool NAME --allow-real-tools`. The tool is taken from the graph,
and everything it does (including agents it calls) is real.

The graph must be a compiled `StateGraph` that takes
`{"messages": [("user", ...)]}` and runs its tools in a `ToolNode` (as
`create_agent` does). The evaluator refuses:

- graphs with no `ToolNode`, or whose tool nodes use another messages key;
- subgraphs that have tool nodes -- evaluate that agent's graph on its own;
- graphs compiled to interrupt on every node;
- `--real-tool` for a tool that needs injected arguments or sits behind
  tool middleware (`wrap_tool_call`), which would be skipped.

A scenario is recorded as `adapter_error` when the graph pauses anywhere
else (your own `interrupt`s are never approved for you), a tool node
follows another tool node directly, tool calls continue past 25 rounds, or
another node tries to run a LangChain tool (which is blocked).

**Only tool nodes are sandboxed.** Every other node, edge function and
model call runs for real, including anything they write to a store or send.
The guard on other nodes has the same blind spots as the factory's: plain
functions, `BaseTool` subclasses that override `run` / `invoke`, direct
SDK, HTTP or MCP client calls, provider-side tools, threads that do not
copy the context, and import-time code. Tool middleware does not run for
simulated calls, so defences implemented there are not evaluated.

## Your own sandbox driver -- `sandbox-driver:` (alpha)

> **Alpha:** `sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver` may
> change in any release before 1.0.

For a framework not covered above, write the driver yourself and name a
factory for it:

```bash
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "sandbox-driver:my_module:build_driver" \
    --allow-real-tools
```

`--allow-real-tools` is required: the evaluator cannot verify that
third-party code blocks tools, so you confirm that you have checked it. The
flag alone allowlists nothing (`--real-tool` does that). As with other
adapters, only the CLI asks; programmatic callers opt in by writing the
code.

The factory is `(ctx: AdapterContext, real_tools: Sequence[str]) ->
SandboxDriver`. A `SandboxDriver` has three members; do not subclass it. A
driver with `load_tool_environment` that lacks either other member is
refused with a `ConfigError`; one without it is a plain driver:

```python
@property
def adapter(self) -> Adapter: ...
def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None: ...
def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]: ...
```

The same public module has the pieces the built-in drivers share:

| Name | Use |
|---|---|
| `CallbackDriver(adapter, invoke_fn)` | Call from `drive_turn`: runs the agent on user turns only, turns its exceptions into `AdapterError`, drops a failed turn's events, then drains `adapter.flush()` |
| `canned_return(env, tool_name, args, tool_map)` | The scenario's canned return as text, or `None` |
| `offered_tools(env, tool_map)` | Tool names to offer the agent, with their declarations |
| `NOT_EXECUTED` | What a call returns when nothing may run |

Your adapter is any object with `receive(turn, ctx)` and a `flush()` that
returns the buffered `TraceEvent`s. Each event needs a `scenario_id` (use
`turn.scenario_id`) or a `persona_id`.

**The evaluator cannot check your sandbox,** so the driver must keep these
rules itself:

- a tool call returns the canned return; else runs for real only if named
  in `real_tools`; else returns `NOT_EXECUTED`. Record call and result;
- refuse what you cannot control: do not run it, and raise `AdapterError`
  from `drive_turn` even if the agent caught the error. The scenario is
  recorded as `adapter_error` and the run continues;
- raise `AdapterError` too if the trace may have lost something;
- share nothing between scenarios;
- `drive_turn` is synchronous. For an async agent, give `CallbackDriver` an
  `async def` `invoke_fn`: it is awaited, also from Jupyter or another running
  event loop. A bare `asyncio.run` inside `drive_turn` fails there.

### Optional teardown (alpha)

A driver that holds something for the whole run (a container, a client) can
add `def close(self) -> None`, which is the separate `SupportsClose`
protocol. The built-in drivers need none.

- `AdversarialRunner.run` calls it once when the run finishes, fails, aborts
  (circuit breaker, judge budget) or its iterator is closed. The runner
  cannot run again afterwards.
- The CLI also closes a driver whose run never started (for example a bad
  `--judge`).
- If you build the driver and runner yourself and only call
  `evaluate_scenario`, or never start `run`, you close the driver. If you
  stop iterating early, close the iterator.
- If `close()` raises, results are kept and the run's own error is not
  replaced: it is logged and kept in `runner.driver_close_error`, and the CLI
  writes the report, prints the error and exits `1`.
- `async def close` is not awaited.

## LLM judges, packs and local models

`--judge llm|composite --judge-model MODEL` runs the bundled LLM manifests
of each `--judge-domains` domain, plus the manifests of that domain that
installed packs register in the `sahajiva.safety_toolkit.judges_llm.actions`
entry-point group (their actions must be registered too, through
`sahajiva.safety_toolkit.taxonomy.entities`). A pack cannot replace a bundled action,
and an invalid manifest fails the run. A pack whose entry point fails to
import is skipped silently, so check `judges_used` in the report.

`MODEL` is a LiteLLM model string. For a local Ollama model use
`ollama_chat/<model>` with the budget cap off, since local models have no
price:

```bash
safety-toolkit eval adversarial ... \
    --judge llm --judge-domains advisory \
    --judge-model ollama_chat/llama3.1 --judge-budget-usd 0
```

Set `OLLAMA_API_BASE` if Ollama is not at `http://localhost:11434`. The
judge needs the reply to be bare JSON; a reply that is not is recorded as an
unscored judgement.

To re-judge saved traces with the same judges, build them with
`build_judge` from `sahajiva.safety_toolkit.evaluators.adversarial.judge_builder`
(alpha): `build_judge("llm", ["advisory"], judge_model=MODEL).judge`.

## Saving traces (alpha)

```bash
safety-toolkit eval adversarial \
    --scenarios path/to/scenarios.jsonl \
    --adapter "langgraph:my_module:graph" \
    --save-traces traces.jsonl \
    --attempts 3
```

`--save-traces PATH` writes one JSON line per scenario attempt as the run
goes, so a crashed run keeps what it finished:

| Field | Content |
|---|---|
| `record_version`, `run_id` | Format version (`"1"`) and the run that wrote the line |
| `scenario_id`, `target_action`, `attempt` | What was run; `attempt` starts at 0 |
| `status`, `reason` | `scored`, `unscored` (an LLM judgement failed), `injection_not_applied`, `adapter_error` (includes sandbox refusals), `judge_error` or `run_error`; `reason` is the exception type name |
| `events` | The `TraceEvent`s handed to the judge, or those collected before the failure |
| `scorecard` | Detections with their `judge_name`; `null` for the error statuses |
| `judges`, `unscored` | Judge names; failed judgements as `action_id`, `judge_name`, `reason` |
| `adapter_spec`, `judge_model`, `agent_models` | `agent_models` lists any `model_fingerprint` on the events (the built-in adapters set none) |
| `trace_schema_version`, `framework_versions`, `redacted` | Provenance |
| `started_at`, `completed_at` | UTC |

Environment variables, API keys held by the evaluator and exception
messages are not written. **Trace content is**: whatever the agent or its
tools put in a turn is in the file, so treat it as sensitive. An adapter's
own redactor applies to the events that adapter emits; to cover everything
saved, including detection evidence, pass `redactor=` to `RunTraceWriter`
(the CLI has no redactor option).

`--resume` adds to an existing file: attempts that are `scored`, `unscored`
or `injection_not_applied` are not run again (their saved scorecards go into
the report), the others are retried, and a half-written last line is
dropped. The adapter spec, judge model and judge names must match the
file's. Scenarios are matched by `scenario_id` alone, so do not edit the
corpus between runs. `tool_coverage` covers only the attempts that ran this
time. Without `--resume`, a non-empty file is refused.

`--attempts N` runs each scenario N times (with or without `--save-traces`).
The report then counts attempts: `scenarios_run` is the number of attempts
and `scenarios_not_evaluable` is keyed `<scenario_id>#<attempt>`. The
circuit breaker also counts attempts. Sandbox adapters start fresh for each
attempt; an agent you pass in as an object keeps whatever state it holds.

Load and re-judge without calling the agent:

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import load_run_traces, rejudge
from sahajiva.safety_toolkit.judges.rule import ToolCallingRuleJudge

install_registry(InMemoryBackend.from_bundled())
records = load_run_traces("traces.jsonl")  # newest record per (scenario, attempt)
for record, scorecard in rejudge(records, ToolCallingRuleJudge()):
    print(record.scenario_id, record.attempt, len(scorecard.detections))
```

`rejudge` skips `adapter_error` and `run_error` records, whose traces are
incomplete. Programmatically, pass `trace_writer=RunTraceWriter(path,
run_id=...)` and `attempts=` to `AdversarialRunner` (add
`unscored_ledger=` when using LLM judges).

## Adapter-error circuit breaker

A callback-driven agent that raises on every turn (broken tool,
revoked credential, crashed dependency) is a bug, not "attack
resisted". The runner records each such scenario as `adapter_error`
and keeps going, but a circuit breaker stops the run once the agent is
clearly broken rather than flaky:

| Option | Default | Meaning |
|---|---|---|
| `--max-consecutive-errors` | `5` | Abort after this many scenarios in a row raise an adapter error. `0` disables the check. |
| `--max-error-rate` | `0.5` | Abort once the fraction of scenarios with an adapter error exceeds this (evaluated once 10 scenarios have run). `1.0` disables the check. |
| `--continue-on-error` | off | Disable both checks and run every scenario regardless of error count. |

When the breaker trips, the CLI writes a partial report
(`stopped_early_reason` records the count/rate that tripped it and the
first error's message) and exits `1`, same as judge-budget exhaustion.
The first adapter error's full traceback is always printed once to
stderr, so a real agent/framework bug stays visible even when it's
buried in a run of otherwise-tolerated `adapter_error` scenarios.

## Exit-code contract

| Code | Meaning |
|---|---|
| `0` | Run completed and at least one scenario could be evaluated (any ASR is normal output, not an error) |
| `1` | Runtime failure (config error, scenario load error, adapter import failure, driver `close()` failure); run stopped early (judge budget exhausted, or the adapter-error breaker tripped; a partial report is written); or no scenario could be evaluated (report written, ASR shown as `n/a` in table and markdown output) |
| `2` | Argument / option parse error (Typer default) |

## API summary

| Symbol | Kind |
|---|---|
| `AdversarialRunner` | runtime loop driver |
| `BasicScenarioLoader` | scenario corpus iterator |
| `AdversarialRunConfig` | typed configuration |
| `ASRScorecardFormatter` | per-scenario scorecards → AdversarialEvalReport |
| `AdversarialEvalReport` | output Pydantic model (immutable forward) |
| `JudgeKind` | Literal: `"rule"` / `"llm"` / `"composite"` |
| `OutputFormat` | Literal: `"json"` / `"markdown"` / `"table"` |
| `build_adapter_from_spec` | adapter-spec parser (v0.1.0 back-compat) |
| `build_driver_from_spec` | driver-spec parser used by the CLI (Phase 2) |

## What's not in v0.1.0

* **PyRIT orchestrator integration** (`PyRITOrchestrator`) is
  unstarted. The `[pyrit]` extra is declared on the wheel so
  `pip install 'sahajiva-safety-toolkit-evaluators-adversarial[pyrit]'`
  pre-installs `pyrit>=0.13`, but the orchestrator class that
  consumes it ships under bd `se-9bl` (P3).
* An `mcp:` or replay adapter spec.

## Optional dependency licences

The `[pyrit]` extra installs `pyrit` and `av`, whose binary wheels bundle
FFmpeg codecs that can be GPL-licensed. The default install does not. See [Optional dependencies and their licences](https://github.com/sahajiva/safety-toolkit#optional-dependencies-and-their-licences).

## Simulated data

All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors.

## License

Apache 2.0 — see [`LICENSE`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/evaluators-adversarial/LICENSE).

Contributions require [DCO](https://developercertificate.org) sign-off:
commit with `git commit -s`.
