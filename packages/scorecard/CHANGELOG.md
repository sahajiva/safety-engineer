# Changelog

All notable changes to `sahajiva-safety-toolkit-scorecard` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-scorecard`; `0.1.0a5` was the last
  under the old name `safety-engineer-scorecard`, which stays on PyPI and gets
  no new versions. Import it as `sahajiva.safety_toolkit.scorecard`.
- The entries below use the new names, also for what was released before.

First published as `0.1.0a5`, on 2026-12-23. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `code_label`, `describe_codes`, `group_codes` and `TaxonomyLabel`: the name and
  group of a taxonomy code, from the installed registry.
- `SessionScorecardBuilder` and `aggregate_scorecards` for per-session and
  cross-session scorecards.
- `StrategyDetector`, which infers strategies from actions occurring together
  in one session.
- Rollups by L1, L2 and L3, and run-manifest helpers.
- JSON, Markdown and terminal-table renderers. The Markdown and table renderers
  show each code with its name, and group the per-action counts.
