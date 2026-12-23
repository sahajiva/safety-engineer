# Changelog

All notable changes to `safety-engineer` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. Alpha: Python APIs and command lines may
change before 1.0.

### Added

- The `safety-engineer` distribution, which installs the adversarial and
  persona-driven evaluators (and through them the core, scenario tooling,
  scorecard, rule judges and text adapters) with one command.
- Extras: `judges` (LLM judges), `adapters` (LangChain, MCP and replay),
  `exporters` (deepeval, Langfuse, OpenTelemetry) and `all`.
