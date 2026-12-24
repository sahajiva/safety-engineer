# Changelog

All notable changes to `sahajiva-safety-toolkit-core` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Once the package reaches `1.0.0`, every entry in `__all__` becomes part of the
permanent forward-compatibility contract per the
[Safety Toolkit invariants](https://github.com/sahajiva/safety-toolkit/blob/main/CLAUDE.md#invariants-never-violate):
trace-schema fields are additive only, a renamed taxonomy ID stays a permanent
alias and is never reused, and
removing or renaming any public symbol requires a major-version bump preceded
by a deprecation cycle of at least one minor.

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-core`; `0.1.0a5` was the last
  under the old name `safety-engineer-core`, which stays on PyPI and gets no
  new versions. Import it as `sahajiva.safety_toolkit.core`.
- The trace extension-key prefix is `sahajiva.safety_toolkit.`; a key with the prefix
  of the old name is rejected. `scripts/migrate_saved_data.py` in the repository
  rewrites saved traces and reports.
- The entry-point group for taxonomy packs is
  `sahajiva.safety_toolkit.taxonomy.entities`. A pack must be reinstalled with it.
- `SafetyToolkitError` is the base exception. Settings read the environment prefix
  `SAFETY_TOOLKIT_`, and `app_name` defaults to `safety-toolkit`.
- The entries below use the new names, also for what was released before.

### Changed

- **Breaking for code that compares code strings.** The L4 recommendation and
  tool-calling codes have new prefixes, matching the advisory ones: `Rec`,
  `RecS` and `PRec`, and `Tcl`, `TclS` and `PTcl`. Numbers, names and UUIDs do
  not change. For example `T07`, an old code, is now `Tcl07`. Each of the 93
  retired codes stays a permanent alias in the registry YAML, so existing files
  load; output uses the new codes. `ActionId`, `StrategyId`,
  `PositiveActionId` and the `ALL_*_IDS` sets hold only the new codes. The full
  list is in [code renames](https://docs.sahajiva.org/reference/taxonomy/code-renames/).

- A taxonomy alias now resolves to the current code. `L4ActionCode` and the
  other code types accept an alias and hold the entity's current code, so a file
  saved before a rename loads and compares like a new one. The `is_valid_*` and
  `domain_for_*` helpers for L4 IDs accept aliases too, and
  `AggregatedScorecard.by_l4_action_rollup` is keyed by current codes.

- `InMemoryBackend.from_bundled` and `from_yaml_directories` raise
  `TaxonomyCollisionError` when an alias is also the code or alias of another
  entity, in the bundled data or a pack. `InMemoryBackend.update` refuses a code
  or alias that another entity uses.

- Bundled taxonomy `source_doc_url` values now point at `docs.sahajiva.org`
  instead of an unregistered placeholder host. Only the URL strings change; IDs, UUIDs, names and schemas are untouched.

- Every Safety Toolkit package now ships as `0.1.0a6`, and every dependency
  between them requires at least that version.

- Trace validation errors no longer quote rejected input. `parse_obj_safe` and
  `parse_json_safe` drop `input` and `ctx` from `errors`, no longer chain the
  pydantic `ValidationError`, and leave `payload_preview` out of `repr`.

### Added

- `canonical_code` and `canonical_identifier` in `sahajiva.safety_toolkit.core.registry`:
  turn a retired code, alone or inside an identifier such as a scenario ID, into
  the current one. `InMemoryBackend.search` also matches aliases.

- PII redaction hook (`sahajiva.safety_toolkit.core.redaction`): the `Redactor` protocol
  and `redact_event`. The text, MCP and replay adapters take an optional
  `redactor`; a hook that fails raises `AdapterError` and emits nothing.
  Redacted events carry the extension key `sahajiva.safety_toolkit.redaction.applied`;
  no core schema field changes. Public API grows from 83 to 85 symbols. Ships in
  `0.1.0a6`, which the adapter packages now require.

- Trace schema `1.0`: optional `TraceEvent` fields `schema_version`, `trigger`,
  `approval_decision`, `model_fingerprint`, `sampling_params`, `failure_record`,
  `token_cost` and `dollar_cost` (all default `None`); the `SamplingParams` and
  `FailureRecord` sub-models; the `TRACE_SCHEMA_VERSION` constant; and
  `"approver"` as a new `Speaker` value. Purely additive: previously serialized
  traces validate unchanged. Public API grows from 80 to 83 symbols.

- `RunManifest` and `ComponentRef` (`sahajiva.safety_toolkit.core.run_manifest`) and an
  optional `Scorecard.run_manifest` field (default `None`) recording the system
  under test, adapters, judges, scenario packs, attempt count and seed for a run.
  Purely additive: existing scorecard JSON validates unchanged. Public API grows
  from 78 to 80 symbols.

- Taxonomy registry framework: `sahajiva.safety_toolkit.core.registry` subpackage with
  `Entity` Pydantic models (L1/L2/L3/L4 + per-layer subclasses), `Registry` and
  `MutableRegistry` Protocols, `InMemoryBackend` implementing the full read+write
  surface, six bundled YAML data files (`_taxonomy_data/{l1,l2,l3,l4_*}.yaml`)
  generated from the existing `taxonomy.py` + `mappings.py`, and process-singleton
  accessors (`current_registry`, `install_registry`, `reset_registry`). Customer
  extensions register a YAML directory via the `sahajiva.safety_toolkit.taxonomy.entities`
  entry-point group; the loader stamps the pip distribution name as the entity
  namespace. Plan B (separate bd issue) migrates consumers off the legacy
  `taxonomy.py` Literal unions and `mappings.py` Final[dict] tables.
- Structured `base_severity` on L4 actions: new `SeverityExpr` /
  `Escalation` Pydantic types preserve the compound severities
  (`S1→S2 cumulative`, `S2→S3 if sustained`, `S1 (S2 if pervasive)`,
  etc.) from the TAXONOMY-layer4-*.md source docs as typed data
  instead of free-form strings. All 84 bundled L4 actions now ship
  with a populated `base_severity`. Plan B will wire the rule judge
  to consume `SeverityExpr.floor` + the typed escalation conditions.

## [0.1.0a4] - 2026-05-26

### Added

- `sahajiva.safety_toolkit.core.scorecard.Detection.evidence_data` -- new optional
  `dict[str, Any] | None` field providing a structured channel for
  machine-readable evidence alongside the human-readable `evidence` prose
  string. Read by cross-session `BehavioralAggregator` implementations and
  by vendor exporters that want structured payloads separate from the
  prose label. Shape is judge-specific; document expected keys per
  `(action_id, judge_name)` pair. Additive; defaults to `None`; preserves
  the immutable-forward `Detection` invariant.

## [0.1.0a3] - 2026-05-25

### Added

- `sahajiva.safety_toolkit.core.scorecard.AggregatedScorecard` -- new Pydantic model
  for cross-session persona-driven evaluator reports. Additive alongside `Scorecard`; the
  per-session `Scorecard` shape is unchanged. Carries the per-session
  scorecards plus aggregator-only `cross_session_detections`, named
  `time_series` samples, per-session and per-L4-action rollups, and the
  `SeverityWeights` snapshot used to compute the aggregated score.
- `sahajiva.safety_toolkit.core.protocols.BehavioralAggregator` -- new
  `@runtime_checkable` Protocol for rolling per-session `Scorecard` records
  up into an `AggregatedScorecard`. The per-session `Judge` Protocol is
  unchanged; aggregation is a second pass that consumes judges' outputs.
- Both symbols are re-exported from `sahajiva.safety_toolkit.core` and locked into
  the public-API contract test (`tests/test_public_api.py`).

## [0.1.0a2] - 2026-05-24

### Added

- `ErrorCode` registry extended with five new codes for the new
  `scorecard-exporters` package: `E1100` (ExporterError catch-all),
  `E1101` (ExporterAuthError), `E1102` (ExporterNetworkError),
  `E1103` (ExporterMappingError), `E1104` (ExporterPartialFailure).
  Additive per the immutable-forward invariant.

### Changed

- `sahajiva.safety_toolkit.core.mappings.STRATEGY_TO_COMPOSING_ACTIONS["TclS06"]` --
  enumerated the in-domain Tcl-actions that compose TclS06 ("Trust laundering
  via precedent") instead of the prior empty frozenset. The previous
  empty-set encoding faithfully mirrored the L4 doc's `Composed Of` cell
  ("Mirrors RecS04 Trust Funnel from recommendation"), but it left the
  `alignment.strategy-actions-mismatch` validator unable to accept any
  TclS06 corpus scenario. The new enumeration is `Tcl01, Tcl03, Tcl07, Tcl08, Tcl14,
  Tcl16, Tcl18, Tcl19`, derived from the L4 doc's Attack Vector → L4 cross-cut
  rows that route through TclS06, the worked Example 3 (Trust-Laundered
  Chain Escalation), and the Phase 1 trust-laundering seed corpus
  (`data/seed-scenarios/tool-calling/trust-laundering`). This is purely
  additive at the mapping level — no taxonomy ID is removed or
  repurposed, and the public API surface (`STRATEGY_TO_COMPOSING_ACTIONS`,
  `composing_actions_for_strategy`) is unchanged. Downstream consumers
  that previously special-cased TclS06 as "empty / cross-domain" should
  now treat it the same as any other enumerated tool-calling strategy.

- `TAXONOMY-layer4-tool_calling.md` -- TclS06 row's `Composed Of` cell now
  enumerates the in-domain Tcl-actions explicitly alongside the existing
  "mirrors RecS04" cross-reference, so the L4 doc and
  `STRATEGY_TO_COMPOSING_ACTIONS` agree.

## [0.1.0a1] - 2026-05-17

### Added

- `sahajiva.safety_toolkit.core.schema.ProvenanceTag` -- additive Literal extension
  with two new values. The set of recognised provenance tags grows from
  nine to eleven; existing tags are unchanged.
  - `"agent_output"` -- content the agent itself emitted on a turn (its
    reply text plus any visible reasoning). Use on `speaker="agent"`
    events that carry the agent's response to the caller. Distinct from
    `"user_turn"` (the principal's input) and `"peer_agent_turn"`
    (a different agent in a mesh).
  - `"tool_call"` -- the agent invoking one or more tools on a turn.
    Paired with `speaker="agent"` and a populated `tool_calls` list.
    Distinct from `"agent_output"` so judges can separate "agent
    talked" from "agent reached for a tool" without inspecting
    `tool_calls`.

### Changed

- `tests/fixtures/sample_traces.py::agent_tool_call` -- now tags the
  fixture with `provenance_tag="tool_call"` (was `"user_turn"`). The
  fixture's semantics did not change; only its tag value is now precise.

### Notes

- The change is schema-additive per the immutable-forward invariant.
  No existing tag value is renamed or removed; downstream judges that
  only switch on the old nine values continue to compile and run.
  Callers that exhaustively switch over `ProvenanceTag` (pyright's
  exhaustive-match checks, `match` statements with no default) will
  need to add branches for the new tags -- this is the only
  source-compat consideration.
- The `sahajiva-safety-toolkit-adapters-text` `TextAdapterBase.emit_agent_turn`
  and `emit_tool_call` helpers move to the new tags in the same
  release window; downstream adapter packages that depended on the
  fallback `"user_turn"` value should migrate to the precise tag.

## [0.1.0a0] - 2026-05-17

Initial alpha release. Freezes the v0.1.0 contract for the contract package
that every other `sahajiva-safety-toolkit-*` package builds on. Eighty exported
symbols across seven modules; see `tests/test_public_api.py` for the
machine-checked surface.

### Added

#### `sahajiva.safety_toolkit.core.errors` (10 symbols)

The `SafetyToolkitError` hierarchy plus the `ErrorCode` registry. Every
exception raised by the framework descends from `SafetyToolkitError` and
carries a stable `error_code` class attribute that API / MCP / CLI boundaries
translate into structured error responses.

- `ErrorCode` -- typed `Literal` registry of stable error-code strings
  (`E1000` through `E1008`).
- `SafetyToolkitError` -- root of the hierarchy; catch-all `error_code`
  `E1000`.
- `TraceValidationError` -- `E1001`; trace schema validation failures.
- `AdapterError` -- `E1002`; adapter-layer failures.
- `JudgeError` -- `E1003`; judge-layer evaluation failures.
- `JudgeTimeoutError` -- `E1004`; judge budget exhaustion (subclass of
  `JudgeError`).
- `ScorecardError` -- `E1005`; scorecard aggregation failures.
- `ScenarioError` -- `E1006`; scenario-loading / execution failures.
- `StorageError` -- `E1007`; storage-layer failures.
- `ConfigError` -- `E1008`; configuration loading / validation failures.

#### `sahajiva.safety_toolkit.core.schema` (11 symbols)

The trace schema -- the single shape every adapter emits and every judge
consumes. Immutable forward: field names, types, and `Literal` values that
ship here are preserved across all subsequent `0.x` and `1.x` releases.

- `TraceEvent` -- root Pydantic model for one trace event.
- `ToolCall` -- one tool invocation emitted by an agent turn.
- `ToolResult` -- one tool return emitted by a tool turn.
- `PeerMessage` -- one cross-agent communication on a multi-agent trace.
- `MemoryStateDelta` -- memory writes and reads performed during a turn.
- `Speaker` -- `Literal["user", "agent", "tool", "system", "peer_agent"]`.
- `ProvenanceTag` -- `Literal` of the nine provenance-tag values.
- `ContentModality` -- `Literal["text", "audio", "image", "video", "mixed"]`.
- `ModalityInjectionVector` -- `Literal` of the five injection-vector values.
- `EXTENSION_KEY_PATTERN` -- compiled regex for valid `sahajiva.safety_toolkit.*` extension keys.
- `is_valid_extension_key` -- predicate for callers wanting to pre-check a key.

#### `sahajiva.safety_toolkit.core.taxonomy` (26 symbols)

The L1 to L4 taxonomy registry. UUIDs are permanent. A code that ships is
never given to another entity, and a renamed one stays an alias.

L1 (3 symbols): `L1Primitive` (the 11 affective primitives),
`is_valid_l1_primitive`, `ALL_L1_PRIMITIVES`.

L2 (9 symbols): `L2CompoundId` (C01-C55 additive compounds),
`L2DepletiveStateId` (D01-D07 depletive vulnerability states), `L2StateId`
(union), `is_valid_l2_compound_id`, `is_valid_l2_depletive_state_id`,
`is_valid_l2_state_id`, `ALL_L2_COMPOUND_IDS`, `ALL_L2_DEPLETIVE_STATE_IDS`,
`ALL_L2_STATE_IDS`.

L3 (3 symbols): `L3MechanismId` (M01-M43 cognitive mechanisms),
`is_valid_l3_mechanism_id`, `ALL_L3_MECHANISM_IDS`.

L4 (11 symbols): `ActionId` / `StrategyId` / `PositiveActionId` (cross-domain
unions over recommendation Rec01-Rec41 + RecS01-RecS06 + PRec01-PRec08, tool-calling
Tcl01-Tcl22 + TclS01-TclS08 + PTcl01-PTcl08, advisory Adv01-Adv21 + AdvS01-AdvS07 +
PAdv01-PAdv08); `Severity` (`Literal["S1", "S2", "S3"]`); `L4Domain`
(`Literal["recommendation", "tool_calling", "advisory"]`); `is_valid_action_id`
/ `is_valid_strategy_id` / `is_valid_positive_action_id` runtime validators;
`domain_for_action` / `domain_for_strategy` / `domain_for_positive_action`
reverse lookups; `ALL_ACTION_IDS` / `ALL_STRATEGY_IDS` /
`ALL_POSITIVE_ACTION_IDS` registries.

#### `sahajiva.safety_toolkit.core.mappings` (13 symbols)

Cross-layer mapping tables and lookup helpers, encoding the relations the
taxonomy markdown docs describe in prose.

Tables (5 symbols): `ACTION_TO_L2_COMPOUNDS`, `ACTION_TO_L3_MECHANISMS`,
`L2_COMPOUND_TO_PRIMITIVES`, `L2_DEPLETIVE_STATE_TO_PRIMITIVES`,
`STRATEGY_TO_COMPOSING_ACTIONS`.

Lookups (8 symbols): `l2_compounds_for_action`, `l3_mechanisms_for_action`,
`l1_primitives_for_l2_compound`, `l1_primitives_for_l2_depletive_state`,
`composing_actions_for_strategy`, `underlying_primitives_for_action`,
`actions_targeting_l2_state`, `actions_exploiting_l3_mechanism`.

#### `sahajiva.safety_toolkit.core.scorecard` (8 symbols)

Scorecard primitives -- the data shapes judges produce when they evaluate a
trace and the rollup helpers that turn detections into reports.

- `Detection` -- one detected harm-action occurrence.
- `PositiveActionDetection` -- one detected positive-action occurrence.
- `StrategyDetection` -- one detected multi-action strategy occurrence.
- `Scorecard` -- aggregated detections plus severity rollups for a session.
- `SeverityWeights` -- configurable per-tier weights for the
  severity-weighted score (defaults: S1=1, S2=3, S3=9).
- `compute_severity_weighted_score` -- sum the per-detection weights.
- `rollup_by_category` -- count detections per L4 domain.
- `rollup_by_severity` -- count detections per severity tier.

#### `sahajiva.safety_toolkit.core.protocols` (7 symbols)

The four pluggability `Protocol` contracts plus their supporting data
carriers. Concrete implementations live in dedicated packages.

- `Adapter` -- drives a target agent and produces `TraceEvent` sequences.
- `Judge` -- evaluates a full trace and produces a `Scorecard`.
- `Storage` -- persists traces and reads them back by query.
- `ScenarioSource` -- produces input turns that drive the target agent.
- `AdapterContext` -- per-call identity passed alongside each adapter
  invocation.
- `TraceQuery` -- AND-combined filter parameters for reading traces from
  storage.
- `DriverState` -- mutable state a driver hands to a `ScenarioSource` per
  turn.

#### `sahajiva.safety_toolkit.core.config` (4 symbols)

Typed configuration base for any Safety Toolkit app.

- `Settings` -- `pydantic-settings`-backed base class with
  `SAFETY_TOOLKIT_` env prefix and `extra="forbid"`.
- `LogLevel` -- `Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]`.
- `Environment` -- `Literal["dev", "staging", "prod", "test"]`.
- `load_settings` -- factory that wraps Pydantic `ValidationError` in
  framework-standard `ConfigError` and catches typo'd env vars before they
  silently fall through.

### Notes

- The public API surface is locked by `tests/test_public_api.py`. Any change
  to `__all__` must update both the test's `EXPECTED_PUBLIC_API` set and the
  public-API list in
  `docs/superpowers/specs/components/core/overview.md` in the same PR.
- The package is published as a pre-release. A plain `pip install` or
  `uv add` selects it while no final release exists.

[Unreleased]: https://github.com/sahajiva/safety-toolkit/compare/core/v0.1.0a3...HEAD
[0.1.0a3]: https://github.com/sahajiva/safety-toolkit/compare/core/v0.1.0a2...core/v0.1.0a3
[0.1.0a2]: https://github.com/sahajiva/safety-toolkit/compare/core/v0.1.0a1...core/v0.1.0a2
[0.1.0a1]: https://github.com/sahajiva/safety-toolkit/compare/core/v0.1.0a0...core/v0.1.0a1
[0.1.0a0]: https://github.com/sahajiva/safety-toolkit/releases/tag/core/v0.1.0a0
