# Changelog

All notable changes to `sahajiva-safety-toolkit-exporters-phoenix` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit and this package is
  `sahajiva-safety-toolkit-exporters-phoenix`
  (old name: `safety-engineer-exporters-phoenix`, never published). Import it
  as `sahajiva.safety_toolkit.exporters.phoenix`.
- Exported attribute and metadata names start with `sahajiva.safety_toolkit.`.
- The entries below use the new names, also for what was released before.

Not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `PhoenixExporter`, which sends a `Scorecard` to Arize Phoenix as span
  annotations, with `TraceEvent` records as spans when supplied.
