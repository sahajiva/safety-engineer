# Changelog

All notable changes to `safety-engineer-evaluators-persona-driven` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `PersonaDrivenRunner`, which runs a simulated persona against an agent over
  many sessions, judges each session and aggregates across them.
- `safety-engineer eval persona-driven`, registered into the `safety-engineer`
  command from `safety-engineer-evaluators-adversarial` (install that package
  to get the command). The only judge kind today is `rule`. It drives the
  agent with the adversarial evaluator's drivers, with the same
  `--allow-real-tools` and `--real-tool` rules.
- `PersonaDrivenRunner.with_driver`. A turn with no agent output raises
  `AdapterError`.
