# Changelog

All notable changes to `safety-engineer-scorecard` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `SessionScorecardBuilder` and `aggregate_scorecards` for per-session and
  cross-session scorecards.
- `StrategyDetector`, which infers strategies from actions occurring together
  in one session.
- Rollups by L1, L2 and L3, and run-manifest helpers.
- JSON, Markdown and terminal-table renderers.
