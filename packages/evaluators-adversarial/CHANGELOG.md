# Changelog

All notable changes to `safety-engineer-evaluators-adversarial` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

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
- The `safety-engineer` command: `eval adversarial`, `registry` and `scaffold`.
  Other packages add `eval` subcommands through the `safety_engineer.cli.eval`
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
