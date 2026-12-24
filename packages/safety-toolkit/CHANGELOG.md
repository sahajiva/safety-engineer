# Changelog

All notable changes to `sahajiva-safety-toolkit` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit`; `0.1.0a5` was the last under the
  old name `safety-engineer`, which stays on PyPI and gets no new versions.
- The command is `safety-toolkit`.
- The entries below use the new names, also for what was released before.

First published as `0.1.0a5`, on 2026-12-23. Alpha: Python APIs and command lines may
change before 1.0.

### Added

- The `sahajiva-safety-toolkit` distribution, which installs the adversarial and
  persona-driven evaluators (and through them the core, scenario tooling,
  scorecard, rule judges and text adapters) with one command.
- Extras: `judges` (LLM judges), `adapters` (LangChain, MCP and replay),
  `exporters` (deepeval, Langfuse, OpenTelemetry) and `all`.
