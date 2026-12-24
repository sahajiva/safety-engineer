# Changelog

All notable changes to `safety-engineer-scenarios-tooling` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Changed

- Seed scenario IDs and target codes use the new L4 codes, as in
  `tool_calling.Tcl07.secret-exfiltration.openai-key`. Scenario files with the
  retired codes still load. See [code renames](https://docs.sahajiva.org/reference/taxonomy/code-renames/).
- A scenario whose `target_action_id` or `expected_strategy` is a retired code
  loads with the current one. `scaffold` accepts a retired code too.
- `ScenarioLicense` now accepts `"CC-BY-4.0"` as well as `"CC-BY-SA-4.0"`.
  This is additive: records that say `CC-BY-SA-4.0` keep validating.
- The default `metadata.license`, and the licence `scaffold_scenario` writes,
  is now `"CC-BY-4.0"`. The seed corpus was `CC-BY-SA-4.0` until 0.1.0a5 and is
  `CC-BY-4.0` from the first release. A record that leaves `license` out now
  loads as `CC-BY-4.0`.
- The validator rule `metadata.license-not-cc-by-sa` keeps its id and now
  accepts both values; its message names them.

### Added

- The `Scenario` model and `load_scenarios_jsonl`.
- `ScenarioValidator`, `validate_file`, `validate_directory` and
  `scaffold_scenario`.
- The `safety-engineer-scenarios` command: `validate`, `scaffold` and `lint`.
- The seed scenario corpus is not included in this package.
