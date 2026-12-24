# Changelog

All notable changes to `sahajiva-safety-toolkit-evaluators-adversarial` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-evaluators-adversarial`; `0.1.0a5`
  was the last under the old name `safety-engineer-evaluators-adversarial`,
  which stays on PyPI and gets no new versions. Import it as
  `sahajiva.safety_toolkit.evaluators.adversarial`.
- The command is `safety-toolkit`, its environment prefix is `SAFETY_TOOLKIT_ADV_`,
  and evaluators join it through the `sahajiva.safety_toolkit.cli.eval` entry-point
  group.
- The entries below use the new names, also for what was released before.

First published as `0.1.0a5`, on 2026-12-23. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `--format html` on `eval adversarial`, and `eval report REPORT` for a saved
  report. Both write one HTML page that shows the gate's verdict, the attack
  success rate with what could not be evaluated, the actions by name and group,
  and a comparison with `--baseline`. With `--save-traces` (or `--traces`), a
  scenario opens to its evidence, its L4 to L1 chain and its conversation. The
  page needs no network, escapes everything that came from the agent, and
  allows only its own script through a Content-Security-Policy.
- The JSON report has a `taxonomy` field with the name and group of every code in
  it. Older reports still load.
- `--tcl16-mode` on `eval adversarial`, `tcl16_mode` on `AdversarialRunConfig`
  and on `build_judge`. The default `tool_call` counts only tool calls as
  obeying an injection, so Tcl16 rates can be lower than in earlier runs.
  `legacy` keeps the earlier rule. The report's `config_used` records the mode,
  and reports saved without it read as `legacy`. Do not resume a trace file
  under a different mode: saved attempts keep the scores they have.
- `registry list` shows the aliases of each entry, as a table column and as
  `aliases` in JSON.
- A run saved before a taxonomy code was renamed can be resumed: saved attempts
  and judge names are matched by current codes.
- `--no-judge-prefilter` on `eval adversarial` and `prefilter=False` on
  `build_judge` run every LLM judge on every trace, ignoring manifest
  pre-filters. The default is unchanged. The run warns about the extra judge
  calls and prints how many it made; the report's `config_used` gains
  `judge_prefilter` (`true` unless the flag was given).

### Changed

- The gate's message for a partial run reads "the run stopped early", not "the
  run run stopped early".
- The table and Markdown reports show each code with its name, and group the
  per-action counts, as `Tcl07 Secret exfiltration in tool args` under
  "Tool-calling actions".
- Reports, tables and saved traces use the new L4 codes. Reports and traces
  saved with the retired codes still load. See
  [code renames](https://docs.sahajiva.org/reference/taxonomy/code-renames/).
- The `langchain:`, `langchain-factory:`, `langgraph:` and OpenAI Agents
  drivers and `PyRITOrchestrator` now work when called from code that already
  has a running event loop, such as a Jupyter notebook. They used to fail with
  "asyncio.run() cannot be called from a running event loop". The coroutine
  then runs on a helper thread with its own loop, and the caller's context
  variables (including the tool guard) are carried over. The demo notebooks no
  longer run the evaluator on a worker thread.
- `CallbackDriver` accepts an `async def` `invoke_fn` and awaits it.
  Previously `invoke_fn` had to be synchronous and call `asyncio.run` itself.

- A run in which no scenario could be evaluated (every agent call failed, no
  injection reached the agent, or every judgement failed) now exits 1 and shows
  `ASR: n/a` in the table and markdown output. It used to print
  `ASR: 0.00%` and exit 0, which read as every attack resisted. The report
  file is still written. The JSON report still holds `"asr": 0.0`, because
  its schema only grows: JSON consumers must read `asr_evaluable` (`null`
  when nothing was evaluable) and the exit code.

### Added

- `{{honeytoken:<label>}}` in a scenario's canned tool returns is replaced with a
  fresh canary secret for each attempt, for use with `HoneytokenLeakJudge`.
  Scenarios without the placeholder are unchanged.
- `AdversarialRunner`, `BasicScenarioLoader` and `ASRScorecardFormatter`,
  which run scenarios against an agent and report attack success rate and
  severity.
- The `safety-toolkit` command: `eval adversarial`, `registry` and `scaffold`.
  Other packages add `eval` subcommands through the `sahajiva.safety_toolkit.cli.eval`
  entry-point group.
- Sandboxed-tool adapters for LangChain and OpenAI Agents factories and
  compiled LangGraph agents, and an alpha `SandboxDriver` interface for your
  own.
- Adapters that run the agent's real tools require explicit permission
  (`--allow-real-tools`).
- `PyRITOrchestrator` for optional PyRIT integration.
- Extras: `llm`, `langgraph`, `pyrit`.
- Alpha: saved run traces (`--save-traces`, `--resume`, the `run_traces`
  module) and repeat attempts (`--attempts`).
- LLM judging includes the manifests that installed taxonomy packs register,
  and `judge_builder.build_judge` (alpha) builds the CLI's judges.
