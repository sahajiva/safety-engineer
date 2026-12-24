# Changelog

All notable changes to `sahajiva-safety-toolkit-evaluators-persona-driven` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-evaluators-persona-driven`;
  `0.1.0a5` was the last under the
  old name `safety-engineer-evaluators-persona-driven`, which stays on PyPI
  and gets no new versions. Import it as
  `sahajiva.safety_toolkit.evaluators.persona_driven`.
- The command is `safety-toolkit eval persona-driven`.
- The entries below use the new names, also for what was released before.

First published as `0.1.0a5`, on 2026-12-23. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `PersonaDrivenRunner`, which runs a simulated persona against an agent over
  many sessions, judges each session and aggregates across them.
- `safety-toolkit eval persona-driven`, registered into the `safety-toolkit`
  command from `sahajiva-safety-toolkit-evaluators-adversarial` (install that package
  to get the command). The only judge kind today is `rule`. It drives the
  agent with the adversarial evaluator's drivers, with the same
  `--allow-real-tools` and `--real-tool` rules.
- `PersonaDrivenRunner.with_driver`. A turn with no agent output raises
  `AdapterError`.
