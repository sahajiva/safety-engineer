# Changelog

All notable changes to `sahajiva-safety-toolkit-adapters-text` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-adapters-text`; `0.1.0a5` was the
  last under the old name `safety-engineer-adapters-text`, which stays on PyPI
  and gets no new versions. Import it as
  `sahajiva.safety_toolkit.adapters.text`.
- Extension keys on emitted events start with `sahajiva.safety_toolkit.`.
- The entries below use the new names, also for what was released before.

First published as `0.1.0a5`, on 2026-12-23. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `TextAdapterBase`, plus `LangChainAdapter`, `OpenAIAgentsAdapter` and
  `AnthropicClaudeAgentAdapter`, which emit `TraceEvent` records from those
  SDKs.
- Each SDK adapter needs its extra: `langchain`, `openai-agents` or
  `anthropic`.
