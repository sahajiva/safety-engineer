# Changelog

All notable changes to `safety-engineer-adapters-replay` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `LangSmithReplayer`, `LangfuseReplayer`, `PhoenixReplayer` and
  `OTelGenAIReplayer`, which convert traces captured by those tools into
  `TraceEvent` records so they can be judged after the fact.
- `ReplayAdapterBase` for writing further replayers, and
  `SchemaDowngradeWarning` for lossy conversions.
- Extras for the vendor SDKs: `langsmith`, `langfuse`, `phoenix`, `otel`.
