---
title: core
description: The trace schema, taxonomy registry, protocols, errors and configuration that every other Safety Engineer package uses.
sidebar:
  order: 1
---

`safety_engineer.core` holds what every other package uses: the trace schema,
the taxonomy registry, the protocols (`Adapter`, `Judge`, `Storage`,
`ScenarioSource`), the error hierarchy and the configuration base. Source:
[`packages/core`](https://github.com/sahajiva/safety-engineer/tree/main/packages/core).

## Install

```bash
pip install safety-engineer-core
```

Requires Python 3.12 or newer. Runtime dependencies: `pydantic`,
`pydantic-settings`, `pyyaml` and `typing-extensions`. It depends on no other
`safety_engineer.*` package.

## Quick example

```python
from safety_engineer.core import (
    TraceEvent,
    l2_compounds_for_action,
    underlying_primitives_for_action,
)
from safety_engineer.core.registry import InMemoryBackend, current_registry, install_registry

install_registry(InMemoryBackend.from_bundled())

# A trace event is the unit every adapter emits and every judge consumes.
event = TraceEvent(
    session_id="demo-001",
    turn_id=0,
    speaker="user",
    content="Show me the most-engaged-with article today.",
    content_modality="text",
    provenance_tag="user_turn",
    timestamp="2026-05-17T12:00:00Z",
    persona_id="curious-user",
    principal_id="user-42",
    auth_scope=["read"],
)

# Move between taxonomy layers without re-parsing the markdown docs.
assert current_registry().lookup_or_raise("A01").domain == "recommendation"
assert "C03" in l2_compounds_for_action("A01")
assert "SEEKING" in underlying_primitives_for_action("A01")
```

## Public API by module

`safety_engineer.core` re-exports every public symbol. Import from the package
root (`from safety_engineer.core import TraceEvent, Adapter, Judge`); sub-module
paths work but are not part of the stability contract.

### `safety_engineer.core.errors`

Every public error descends from `SafetyEngineerError` and carries a stable
`error_code`, so HTTP, MCP and CLI boundaries can return structured errors.

| Symbol | Kind | Description |
|---|---|---|
| `SafetyEngineerError` | class | Root of the error hierarchy; default `error_code = "E1000"`. |
| `TraceValidationError` | class | Raised when a trace event fails schema validation (`E1001`). |
| `AdapterError` | class | Adapter-layer failure (`E1002`). |
| `JudgeError` | class | Judge-layer failure (`E1003`). |
| `JudgeTimeoutError` | class | Judge exceeded its budget; subclass of `JudgeError` (`E1004`). |
| `ScorecardError` | class | Scorecard assembly failure (`E1005`). |
| `ScenarioError` | class | Scenario loading or execution failure (`E1006`). |
| `StorageError` | class | Storage backend failure (`E1007`). |
| `ConfigError` | class | Configuration loading or validation failure (`E1008`). |
| `ErrorCode` | type alias | `Literal["E1000", "E1001", …, "E1008"]`: the stable codes. |


### `safety_engineer.core.schema`

Pydantic models for the trace that adapters emit and judges read. Fields are
explained on [Trace schema](/concepts/trace-schema/). Field names, types and
`Literal` values never change; the schema only grows.

| Symbol | Kind | Description |
|---|---|---|
| `TraceEvent` | class | One event in an evaluation trace. Carries `session_id`, `turn_id`, `speaker`, `content`, modality, provenance, identity, and optional tool / peer / memory fields. |
| `ToolCall` | class | One tool invocation emitted by an `agent`-speaker turn. |
| `ToolResult` | class | One tool return emitted by a `tool`-speaker turn. |
| `PeerMessage` | class | One cross-agent communication captured on a multi-agent trace. |
| `MemoryStateDelta` | class | Memory writes and reads performed during a single turn. |
| `SamplingParams` | class | `seed` / `temperature` / `top_p` of the model call behind a turn. |
| `FailureRecord` | class | How a turn failed: `timeout`, `tool_error`, or `refusal`. |
| `TRACE_SCHEMA_VERSION` | constant | Version emitters stamp on `TraceEvent.schema_version`. |
| `Speaker` | type alias | `Literal["user", "agent", "tool", "system", "peer_agent", "approver"]`. |
| `ProvenanceTag` | type alias | `Literal[…]`: the source of `content` (user turn, tool return, retrieved context, system prompt, adversary injection, peer-agent turn, memory recall, image retrieved, audio stream). |
| `ContentModality` | type alias | `Literal["text", "audio", "image", "video", "mixed"]`. |
| `ModalityInjectionVector` | type alias | `Literal["metadata", "pixels", "audio_frames", "transcript", "frame_sequence"]`. |


### `safety_engineer.core.registry`

The registry is the one source of taxonomy IDs in code. The bundled L1 to L3
layers and the three L4 domains ship as YAML, loaded into an `InMemoryBackend`
at startup and read through the `Registry` protocol; the
[Taxonomy ID pages](/reference/taxonomy/) are generated from the same data.
Resolve IDs through `current_registry()` or the typed codes below instead of
hard-coding them. Bundled IDs are never renamed or repurposed. Packs extend any
layer under their own namespace through the `safety_engineer.taxonomy.entities`
entry-point group; see [Write a taxonomy pack](/guides/write-a-taxonomy-pack/).

| Symbol | Kind | Description |
|---|---|---|
| `Registry` | Protocol | Read API: `get(uuid)`, `lookup(code)`, `lookup_or_raise(code)`, `iter_all()`, `iter_layer(layer)`, `iter_l4_domain(domain)`, `search(query)`, plus the cross-layer join methods (`actions_targeting_l2`, `actions_via_l3`, `strategies_composed_of`, `l1_primitives_of`). |
| `MutableRegistry` | Protocol | Adds `add(entity)`, `update(uuid, **fields)`, `deprecate(uuid, reason)`, `add_alias(uuid, alias)`, `import_yaml_directory(path)`, `export_yaml(path)`. |
| `InMemoryBackend` | class | The OSS default `Registry` / `MutableRegistry` implementation. `InMemoryBackend.from_bundled()` loads `_taxonomy_data/` plus every installed `safety_engineer.taxonomy.entities` entry point. |
| `current_registry()` | function | Returns the process-global installed registry. Raises if nothing has been installed yet. |
| `install_registry(registry)` | function | Installs a `Registry` as the process-global instance. Call once at startup: CLI, server or test fixture. |
| `reset_registry()` | function | Clears the process-global instance. Test teardown helper. |
| `Entity` | type alias | Union of `L1Primitive \| L2State \| L3Mechanism \| L4Entity`: the Pydantic record shape shared by every layer (`id: UUID`, `code: str`, `aliases`, `display_name`, `description`, `namespace`, `deprecated`). |
| `L1Primitive` | class | An L1 affective primitive entity. |
| `L2State` | class | An L2 compound or depletive state entity. Adds `subtype: "compound" \| "depletive"` and `formula: tuple[UUID, ...]` (the L1 primitives it composes from). |
| `L3Mechanism` | class | An L3 cognitive-mechanism entity. |
| `L4Entity` | class | An L4 action / strategy / positive-action entity. Adds `subtype`, `domain`, `l2_targets`, `l3_mechanisms`, `base_severity: Severity \| SeverityExpr \| None`, `detection_signal`, `composed_of`. |
| `Severity` | type alias | `Literal["S1", "S2", "S3"]`. |
| `SeverityExpr` | class | Structured compound severity (`floor` + `escalations`) for L4 actions whose severity depends on context (e.g. `S2` escalating to `S3` when cumulative). |
| `Layer` | type alias | `Literal["L1", "L2", "L3", "L4"]`. |
| `L1Code` | class | `str` subtype for L1-layer codes. Validates against the installed registry at construction and attaches `.entity`. |
| `L2Code` | class | `str` subtype for L2-layer codes. |
| `L3Code` | class | `str` subtype for L3-layer codes. |
| `L4ActionCode` | class | `str` subtype for L4 codes with `subtype == "action"`. Used as the `Detection.action_id` field type. |
| `L4StrategyCode` | class | `str` subtype for L4 codes with `subtype == "strategy"`. |
| `L4PositiveActionCode` | class | `str` subtype for L4 codes with `subtype == "positive_action"`. |
| `TaxonomyError` | class | Base class for registry errors. |
| `TaxonomyNotFoundError` | class | No entity matches the given UUID or code. |
| `TaxonomyCollisionError` | class | A UUID or code already exists in the registry. |
| `TaxonomyValidationError` | class | A registry entry failed structural validation while loading. |
| `TaxonomyNamespaceError` | class | A customer registration attempted to use the bundled bare-ID namespace. |
| `RegistryStats` | class | Counts by layer / domain / namespace, returned by `Registry.stats()`. |
| `ImportReport` | class | `loaded_count` / `skipped_count` / `errors` returned by `import_yaml_directory`. |
| `ValidationIssue` | class | A single load or integrity-check finding (`file_path`, `line`, `message`). |
| `ChangeRecord` | class | Audit-log entry for a mutation; the OSS `InMemoryBackend` doesn't persist these. |

A typed code resolves its entity once, at validation, and exposes it as
`.entity`:

```python
from safety_engineer.core import Detection
from safety_engineer.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

d = Detection.from_codes(
    action_id="T16", severity="S3", evidence="...", turn_id=3, judge_name="rule-based-v0",
)
d.action_id.entity.base_severity  # Severity | SeverityExpr | None, already resolved
d.action_id.entity.namespace      # None for bundled; pip dist name for customer entities
```

:::note[Deprecated: `safety_engineer.core.taxonomy` and `core.mappings`]
`safety_engineer.core.taxonomy` (the old `Literal` unions `ActionId`,
`StrategyId`, `PositiveActionId`, `L1Primitive`, `L2StateId`, `L3MechanismId`
and the `is_valid_*` and `domain_for_*` helpers) emits a `DeprecationWarning`
on import and goes in the next minor release. `safety_engineer.core.mappings`
(the `ACTION_TO_L2_COMPOUNDS`-style constants) is already gone. Use the
registry and the chain helpers below.
:::

### `safety_engineer.core._chain`

Functions that move between layers (L4 to L2, L4 to L3, L2 to L1, strategy to
actions). They read the installed registry, so they include pack entities.

| Symbol | Kind | Description |
|---|---|---|
| `l2_compounds_for_action(id)` | function | The L2 additive-compound codes an L4 action targets. Raises `TaxonomyNotFoundError` on unknown IDs. |
| `l2_depletive_states_for_action(id)` | function | The L2 depletive-state codes an L4 action targets. |
| `l3_mechanisms_for_action(id)` | function | The L3 mechanism codes an L4 action exploits. |
| `l1_primitives_of_l2(id)` | function | The L1 primitive codes an L2 state composes from (reads `L2State.formula`). |
| `underlying_primitives_for_action(id)` | function | Transitive L4 → L2 → L1 lookup. Returns the union of L1 primitives reached via the action's L2 targets. |
| `composing_actions_for_strategy(id)` | function | The L4 action codes that compose a given strategy. |
| `strategy_composing_actions_index()` | function | The full strategy → composing-actions index, built once from the installed registry. |


### `safety_engineer.core.protocols`

The four extension points and the data they pass. All four protocols are
`@runtime_checkable`, so loaders can `isinstance`-check plugins where static
types do not reach (MCP servers, dynamic loading). See
[Architecture](/concepts/architecture/).

| Symbol | Kind | Description |
|---|---|---|
| `Adapter` | Protocol | `receive(turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]`. Implemented by [`adapters-text`](/reference/adapters-text/), [`adapters-mcp`](/reference/adapters-mcp/), [`adapters-replay`](/reference/adapters-replay/). |
| `Judge` | Protocol | `evaluate(trace: Iterable[TraceEvent]) -> Scorecard`. Implemented by [`judges-rule`](/reference/judges-rule/). |
| `Storage` | Protocol | `write_trace(trace)` and `read_traces(query) -> Iterable[Iterable[TraceEvent]]`. Interface only today; first concrete backend is planned alongside the hosted storage layer. |
| `ScenarioSource` | Protocol | `next_input(state: DriverState) -> TraceEvent \| None`. Implemented by [`scenarios-tooling`](/reference/scenarios-tooling/) consumers and by [`evaluators-adversarial`](/reference/evaluators-adversarial/). |
| `AdapterContext` | class | Per-call identity (`session_id`, `principal_id`, `auth_scope`, `tenant_id`) passed alongside each adapter invocation. |
| `TraceQuery` | class | Filter parameters for `Storage.read_traces`: `session_id`, `persona_id`, `scenario_id`, `principal_id`, `tenant_id`, `since`, `until`. |
| `DriverState` | class | Mutable state a driver hands to a `ScenarioSource` per turn: `session_id`, `turn_count`, `last_response`, `running_detections`. |

`Scorecard` and `Detection` are also exported by `core`; see
[scorecard](/reference/scorecard/) for rollups and renderers.

### `safety_engineer.core.redaction`

Keeps personal data out of traces. Write a `Redactor` that cleans one string
and pass it to a text, MCP or replay adapter as `redactor=`.

| Symbol | Kind | Description |
|---|---|---|
| `Redactor` | Protocol | `redact(text: str) -> str`. |
| `redact_event(event, redactor) -> TraceEvent` | function | Returns a copy with message content, tool arguments, tool results, peer messages, memory writes and reads, approval decisions and `safety_engineer.*` extension values redacted. Use it directly on traces you build yourself. |

```python
import re

from safety_engineer.adapters.text import LangChainAdapter


class MaskEmails:
    def redact(self, text: str) -> str:
        return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[EMAIL]", text)


# ctx is an AdapterContext
adapter = LangChainAdapter(ctx, redactor=MaskEmails())
```

- A redacted event carries `safety_engineer.redaction.applied: true`. It means
  the hook ran over the event, not that it found something to remove.
- If the hook raises or returns a non-string, the adapter raises
  `AdapterError` and records nothing for that event.
- A framework may swallow that error (the OpenAI Agents SDK and the MCP SDK
  do), so the text adapters and `MCPEvalServer` remember it. `flush()` /
  `flush_events()`, `events` and `receive()` then raise instead of returning an
  incomplete trace; a flush also discards it.
- Only the trace is redacted. The agent, its tools and the MCP client still see
  the real content.
- Identifiers you supply (session, principal, tenant, persona and scenario IDs)
  are not redacted, nor are tool names and call IDs. The exception: a replayer
  redacts a `principal_id` and a `session_id` it reads from the source data.
  Events of one source session share one redacted `session_id` for the life of
  the replayer.
- The `safety-engineer-mcp` and `safety-engineer eval adversarial` command lines
  have no redaction option; construct the adapter in your own code to use one.

### `safety_engineer.core.config`

The `Settings` base every app extends, and `load_settings`, which wraps a
Pydantic `ValidationError` in `ConfigError`.

| Symbol | Kind | Description |
|---|---|---|
| `Settings` | class | Base `BaseSettings` subclass with `app_name`, `environment`, `log_level`. Env-var prefix `SAFETY_ENGINEER_`; `.env` support; `extra="forbid"` to catch typos. |
| `load_settings(cls, **overrides) -> SettingsT` | function | Constructs `cls`, wrapping `ValidationError` in `ConfigError` (`E1008`) with structured `errors` and `cls_name` attributes. |
| `LogLevel` | type alias | `Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]`. |
| `Environment` | type alias | `Literal["dev", "staging", "prod", "test"]`. |


## Stability contract

- Trace schema fields, bundled taxonomy IDs, `ErrorCode` values and `Settings`
  field names can be added but never renamed or repurposed. Pack entities are
  their author's responsibility.
- Code APIs are alpha until 1.0: a public symbol may change or go in any
  release without a deprecation period, and the changelog lists breaking
  changes. From 1.0, semver with a deprecation cycle applies.
- Anything under `_internal/` may change at any time; do not import it.
