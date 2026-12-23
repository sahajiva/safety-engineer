---
title: core
description: Trace schema, taxonomy registry, protocols, errors, and config — the stable contract every other package consumes.
sidebar:
  order: 1
---

`safety_engineer.core` defines the contract every other Safety Engineer
package consumes: the trace schema, the taxonomy registry, the pluggability
Protocols (`Adapter`, `Judge`, `Storage`, `ScenarioSource`), the error
hierarchy, and the configuration base.

Taxonomy IDs and the trace schema are forward-compatible; see the
[stability contract](#stability-contract).

The package README in
[`packages/core/README.md`](https://github.com/sahajiva/safety-engineer/tree/main/packages/core)
is the canonical source. This page mirrors the public API grouped by module
for navigability; the README documents end-to-end usage.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install safety-engineer-core`.

Requires Python 3.12+. Runtime dependencies: `pydantic`, `pydantic-settings`,
`typing-extensions`. The package depends on no other `safety_engineer.*`
package and never will — see the
[architecture concepts page](/concepts/architecture/) for why.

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

The `safety_engineer.core.__init__` namespace re-exports every public
symbol. Importing from the package root is the supported pattern; importing
from sub-modules is allowed but not part of the stability contract.

```python
from safety_engineer.core import TraceEvent, Adapter, Judge  # canonical
```

### `safety_engineer.core.errors`

The framework's error hierarchy. Every public error descends from
[`SafetyEngineerError`][core-errors] and carries a stable
`error_code` from the [`ErrorCode`][core-errors] registry so that HTTP, MCP,
and CLI boundaries can render structured error responses without raising
generic `Exception`s.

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
| `ErrorCode` | type alias | `Literal["E1000", "E1001", …, "E1008"]` — typed registry of stable codes. |

Source:
[`packages/core/src/safety_engineer/core/errors.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/errors.py).

[core-errors]: https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/errors.py

### `safety_engineer.core.schema`

Pydantic models for the trace schema — the wire format every
[adapter](/reference/adapters-text/) emits and every
[judge](/reference/judges-rule/) consumes. Field-level reference lives on
the [trace schema concepts page](/concepts/trace-schema/).

The schema is **immutable forward**: field names, types, and the values of
`Literal` aliases ship forever. Additive changes only.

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
| `ProvenanceTag` | type alias | `Literal[…]` — source of `content` (user turn, tool return, retrieved context, system prompt, adversary injection, peer-agent turn, memory recall, image retrieved, audio stream). |
| `ContentModality` | type alias | `Literal["text", "audio", "image", "video", "mixed"]`. |
| `ModalityInjectionVector` | type alias | `Literal["metadata", "pixels", "audio_frames", "transcript", "frame_sequence"]`. |

Source:
[`packages/core/src/safety_engineer/core/schema.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/schema.py).

### `safety_engineer.core.registry`

The taxonomy registry — the **single source of truth for taxonomy IDs in
code.** L1 primitives, L2 states, L3 mechanisms, and the three L4 domains
(recommendation, tool-calling, advisory) ship as bundled YAML data loaded
into an `InMemoryBackend` at process start, queried through the `Registry`
Protocol. Never hardcode an ID outside this module; always resolve through
`current_registry()` or the typed code subtypes below.

**Bundled taxonomy IDs are immutable forward**: once an ID ships, it can
never be renamed or repurposed. Customers extend any layer under their own
pip distribution's namespace via the `safety_engineer.taxonomy.entities`
entry-point group — see the
[write-a-taxonomy-pack guide](/guides/write-a-taxonomy-pack/) for the
end-to-end walkthrough.

| Symbol | Kind | Description |
|---|---|---|
| `Registry` | Protocol | Read API: `get(uuid)`, `lookup(code)`, `lookup_or_raise(code)`, `iter_all()`, `iter_layer(layer)`, `iter_l4_domain(domain)`, `search(query)`, plus the cross-layer join methods (`actions_targeting_l2`, `actions_via_l3`, `strategies_composed_of`, `l1_primitives_of`). |
| `MutableRegistry` | Protocol | Adds `add(entity)`, `update(uuid, **fields)`, `deprecate(uuid, reason)`, `add_alias(uuid, alias)`, `import_yaml_directory(path)`, `export_yaml(path)`. |
| `InMemoryBackend` | class | The OSS default `Registry` / `MutableRegistry` implementation. `InMemoryBackend.from_bundled()` loads `_taxonomy_data/` plus every installed `safety_engineer.taxonomy.entities` entry point. |
| `current_registry()` | function | Returns the process-global installed registry. Raises if nothing has been installed yet. |
| `install_registry(registry)` | function | Installs a `Registry` as the process-global instance. Call once at app startup — CLI, server, or test fixture. |
| `reset_registry()` | function | Clears the process-global instance. Test teardown helper. |
| `Entity` | type alias | Union of `L1Primitive \| L2State \| L3Mechanism \| L4Entity` — the Pydantic record shape shared by every layer (`id: UUID`, `code: str`, `aliases`, `display_name`, `description`, `namespace`, `deprecated`). |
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

Each code subtype resolves the entity once at validation time and exposes it
as `.entity`, so downstream code doesn't need a second registry round-trip:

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

Source:
[`packages/core/src/safety_engineer/core/registry/`](https://github.com/sahajiva/safety-engineer/tree/main/packages/core/src/safety_engineer/core/registry).

For the human-readable walkthrough of what each ID *means*, see the
[taxonomy concepts page](/concepts/taxonomy/). For extending the taxonomy
with your own entities, see the
[write-a-taxonomy-pack guide](/guides/write-a-taxonomy-pack/).

:::note[Deprecated: `safety_engineer.core.taxonomy` and `core.mappings`]
The old hardcoded `Literal`-union module (`safety_engineer.core.taxonomy`,
with its `ActionId` / `StrategyId` / `PositiveActionId` / `L1Primitive` /
`L2StateId` / `L3MechanismId` aliases and `is_valid_*` / `domain_for_*`
helpers) is deprecated — importing it emits a `DeprecationWarning` and it
will be removed in the next minor release. `safety_engineer.core.mappings`
(the `ACTION_TO_L2_COMPOUNDS`-style dict constants) has already been
**deleted**. Use the registry above, and the chain helpers documented next,
instead.
:::

### `safety_engineer.core._chain`

Cross-layer lookup helpers. Encode the L4 → L2, L4 → L3, L2 → L1, and
Strategy → Actions relations the taxonomy markdown describes in prose, so
downstream code (judges, scorecards, reports) can move
between layers programmatically. These read from the installed registry —
they replace the old `core.mappings` dict constants with function calls that
stay correct as customer extensions are loaded.

| Symbol | Kind | Description |
|---|---|---|
| `l2_compounds_for_action(id)` | function | The L2 additive-compound codes an L4 action targets. Raises `TaxonomyNotFoundError` on unknown IDs. |
| `l2_depletive_states_for_action(id)` | function | The L2 depletive-state codes an L4 action targets. |
| `l3_mechanisms_for_action(id)` | function | The L3 mechanism codes an L4 action exploits. |
| `l1_primitives_of_l2(id)` | function | The L1 primitive codes an L2 state composes from (reads `L2State.formula`). |
| `underlying_primitives_for_action(id)` | function | Transitive L4 → L2 → L1 lookup. Returns the union of L1 primitives reached via the action's L2 targets. |
| `composing_actions_for_strategy(id)` | function | The L4 action codes that compose a given strategy. |
| `strategy_composing_actions_index()` | function | The full strategy → composing-actions index, built once from the installed registry. |

Source:
[`packages/core/src/safety_engineer/core/_chain.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/_chain.py).

### `safety_engineer.core.protocols`

The four pluggability Protocols and their supporting data carriers. Every
adapter, judge, storage backend, and scenario source implements one of
these — the framework's *only* sanctioned extension points. See the
[architecture concepts page](/concepts/architecture/) for the bigger
picture.

All four Protocols are `@runtime_checkable` so plugin loaders can
`isinstance`-check at boundaries that lack static-type guarantees (MCP
servers, dynamic loaders); structural typing is the primary verification
path.

| Symbol | Kind | Description |
|---|---|---|
| `Adapter` | Protocol | `receive(turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]`. Implemented by [`adapters-text`](/reference/adapters-text/), [`adapters-mcp`](/reference/adapters-mcp/), [`adapters-replay`](/reference/adapters-replay/). |
| `Judge` | Protocol | `evaluate(trace: Iterable[TraceEvent]) -> Scorecard`. Implemented by [`judges-rule`](/reference/judges-rule/). |
| `Storage` | Protocol | `write_trace(trace)` and `read_traces(query) -> Iterable[Iterable[TraceEvent]]`. Interface only today; first concrete backend is planned alongside the hosted storage layer. |
| `ScenarioSource` | Protocol | `next_input(state: DriverState) -> TraceEvent \| None`. Implemented by [`scenarios-tooling`](/reference/scenarios-tooling/) consumers and by [`evaluators-adversarial`](/reference/evaluators-adversarial/). |
| `AdapterContext` | class | Per-call identity (`session_id`, `principal_id`, `auth_scope`, `tenant_id`) passed alongside each adapter invocation. |
| `TraceQuery` | class | Filter parameters for `Storage.read_traces` — `session_id`, `persona_id`, `scenario_id`, `principal_id`, `tenant_id`, `since`, `until`. |
| `DriverState` | class | Mutable state a driver hands to a `ScenarioSource` per turn — `session_id`, `turn_count`, `last_response`, `running_detections`. |

Source:
[`packages/core/src/safety_engineer/core/protocols.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/protocols.py).

`Scorecard` and `Detection` are also exported by `core`; see the
[scorecard reference](/reference/scorecard/) for rollups and renderers.

### `safety_engineer.core.redaction`

Keeps personal data out of traces. You write a `Redactor`, which only has to
clean one piece of text, and pass it to an adapter as `redactor=`. The text,
MCP and replay adapters all accept it.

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

The `pydantic-settings`-backed `Settings` base every app extends, plus the
`load_settings` factory that wraps Pydantic `ValidationError`s in the
framework-standard `ConfigError`.

| Symbol | Kind | Description |
|---|---|---|
| `Settings` | class | Base `BaseSettings` subclass with `app_name`, `environment`, `log_level`. Env-var prefix `SAFETY_ENGINEER_`; `.env` support; `extra="forbid"` to catch typos. |
| `load_settings(cls, **overrides) -> SettingsT` | function | Constructs `cls`, wrapping `ValidationError` in `ConfigError` (`E1008`) with structured `errors` and `cls_name` attributes. |
| `LogLevel` | type alias | `Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]`. |
| `Environment` | type alias | `Literal["dev", "staging", "prod", "test"]`. |

Source:
[`packages/core/src/safety_engineer/core/config.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/core/src/safety_engineer/core/config.py).

## Stability contract

`core` is the contract every other package consumes, so it follows the
strictest stability rules in the project:

- **Trace schema fields, bundled taxonomy IDs, `ErrorCode` values, and
  `Settings` field names are immutable forward.** They can be added; never
  renamed or repurposed. Customer taxonomy extensions live under their pip
  distribution's namespace and are the extender's own forward-compatibility
  responsibility — see the
  [write-a-taxonomy-pack guide](/guides/write-a-taxonomy-pack/).
- **Code APIs are alpha until 1.0.** A public symbol may change or go in
  any release, without a deprecation period; the changelog lists breaking
  changes. From 1.0, semver with a deprecation cycle applies.
- **Anything under `_internal/` is free to change** at any time. Don't
  import from it; nothing keeps the import path stable.

See the [CLAUDE.md invariants table](https://github.com/sahajiva/safety-engineer/blob/main/CLAUDE.md#invariants-never-violate)
for the full list.

## Full documentation

- [Package README on GitHub](https://github.com/sahajiva/safety-engineer/tree/main/packages/core) —
  canonical source.
- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/core/overview.md) —
  interface contract and phase timeline.
- [Trace Schema concepts](/concepts/trace-schema/) — field-by-field reference.
- [Taxonomy concepts](/concepts/taxonomy/) — what each ID means.
- [Write a taxonomy pack](/guides/write-a-taxonomy-pack/) — extend the
  taxonomy with your own L1–L4 entities.
- [Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/) —
  author an LLM judge for one of those L4 actions, keyed on the
  `L4ActionCode` your extension registers.
- [Architecture concepts](/concepts/architecture/) — how `core` fits the rest.
