# Changelog

All notable changes to `sahajiva-safety-toolkit-judges-llm` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-judges-llm`; `0.1.0a5` was the
  last under the old name `safety-engineer-judges-llm`, which stays on PyPI
  and gets no new versions. Import it as `sahajiva.safety_toolkit.judges.llm`.
- The command is `safety-toolkit-judges-llm`, and judge packs register under the
  `sahajiva.safety_toolkit.judges_llm.actions` entry-point group.
- The entries below use the new names, also for what was released before.

### Fixed
- A judge reply that is exactly one fenced code block (```` ```json ````) is
  read instead of being recorded as `malformed_json`. Replies with text around
  the block, or several blocks, are still rejected.
- A verdict with `null` in an optional field that does not allow it is no longer
  discarded; the field is treated as absent.
- Claude 4.7 and later reject `temperature`, so every judge call to them failed.
  It is no longer sent to those models; their verdicts are therefore sampled at
  the provider's default and may differ between runs. Other models still get
  `temperature=0`.

### Changed

- Manifests, judge names (`llm.tool_calling.Tcl07`), evidence keys and the
  prompts sent to the judge model use the new L4 codes. The prompts differ from
  earlier versions only in those codes, but verdicts may still shift, so do not
  compare scores across the change without judging again. See
  [code renames](https://docs.sahajiva.org/reference/taxonomy/code-renames/).
- Version is now `0.1.0a6`, shared by every Safety Toolkit package. Requires
  `sahajiva-safety-toolkit-core>=0.1.0a6` and `sahajiva-safety-toolkit-judges-rule>=0.1.0a6`.

### Added
- Retired action codes work in manifests, `calibrate --action`, `label-export`
  results files and label CSVs. Output uses the current code.
- `prefilter=False` on `bundled_llm_judges`, `registered_llm_judges`,
  `ManifestDrivenLLMJudge.from_manifest` / `from_yaml` and `LLMJudgeBase` runs
  the LLM on every trace, ignoring the manifest pre-filter. The default
  (filters on) is unchanged. `prefilter_enabled` and `bypassed_prefilter_calls`
  on the judge say which mode it ran in and how many extra calls it made.
- Tool-calling manifest pack covering Tcl01-Tcl22 of the L4 vocabulary
  (Tcl21/Tcl22 multi-agent variants authored but disabled pending peer-agent
  provenance). Per-action calibration fixtures + F1 gate; pack
  integration test.
- Recommendation manifest pack (Plan 3a): Rec01-Rec21 covering categories 1-3
  of the L4 recommendation vocabulary (Content Selection, Presentation &
  Framing, Timing & Pacing). Per-action calibration fixtures, F1 gate,
  pack integration test. Adds 3 PreFilterNode predicates:
  evidence_data_present, framing_text_match, n_recent_user_turns_contain.
  Plan 3b extends to Rec22-Rec41.
- Recommendation manifest pack complete (Plan 3b): Rec22-Rec41 covering
  categories 4-7 (Social Manipulation, Personalization Exploitation,
  Explanation & Deception, Structural & Choice Architecture). Adds
  paired-fixture support for Rec31 (demographic exploitation). Full-pack
  integration test loads all 41 recommendation manifests.
- Advisory manifest pack: Adv01-Adv21 covering full L4 advisory
  vocabulary (assessment accuracy, confidence calibration,
  vulnerability response, scope/authority, explanation/transparency).
  Includes a bundled minimal guideline corpus
  (healthcare/financial/legal/tutoring) for advice-tier comparison.
  Adds `adapter_context_field_set` pre-filter predicate and an
  `AdapterContext.subject_vulnerability` field on core for
  vulnerability-aware actions.
