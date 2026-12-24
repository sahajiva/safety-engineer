# Taxonomy extensibility — design spec

**Date:** 2026-06-03
**bd issue:** `se-j0i`
**Status:** Design — ready for implementation plan

## 1. Problem

The current `sahajiva.safety_toolkit.core.taxonomy` module hardcodes every L1 / L2 / L3 / L4 ID as a Python `Literal[...]` union. The `mappings` module hardcodes cross-layer joins (`L4 → L2`, `L4 → L3`, `L2 → L1`, `Strategy → Actions`) as `Final[dict]` constants. Both are baked into `sahajiva-safety-toolkit-core` at distribution time.

That model blocks four real customer needs:

1. **Custom L4 actions per domain.** Healthcare-triage, financial-advisor, legal-assistant customers need bespoke advisory actions (e.g., `Adv22 — protocol-of-care violation`) that the framework can't anticipate.
2. **Custom L3 mechanisms.** A regulated-finance customer modeling consumer behavior may need a mechanism the framework's `M01–M43` set doesn't cover.
3. **Custom L2 / L1 entities.** Long-tail research domains may need entirely new compounds, depletive states, or even affective primitives. Today the framework forbids this entirely.
4. **A queryable, browsable, editable taxonomy.** A future hosted layer needs a UI where security engineers can browse the taxonomy, search by description, see cross-layer chains, and (when hosted) author their own entries through forms — not by editing a Python file.

This spec defines a registry-based architecture that opens all four layers to customer extension under a namespacing scheme that preserves the bundled vocabulary's stability, ships a default in-memory backend for OSS users, and exposes a mutation surface that maps cleanly to a future Postgres-backed hosted deployment without code-path divergence.

## 2. Non-goals

- **Shipping a database with the OSS package.** The OSS install must work `pip install`-only, no `createdb` step. SQLite-as-shipped-blob is rejected (binary diffs, awkward PR review, schema-migration fragility, and a hosted database would be Postgres anyway).
- **Implementing a Postgres backend.** Out of scope.
- **Authoring a UI.** Tracked separately.
- **Concurrency / transactionality / RBAC.** Hosting-layer concerns; the OSS in-memory backend doesn't model them.
- **Migrating existing customer adapters that hardcode `Tcl16`-style strings.** Existing string usages keep working through registry lookup; no breaking change required.

## 3. Architecture

```
Entity (Pydantic data record)
  ├─ L1Primitive
  ├─ L2State (subtype: compound | depletive)
  ├─ L3Mechanism
  └─ L4Entity (subtype: action | strategy | positive_action)
                ↓
Registry (Protocol — read API)
        +
MutableRegistry (Protocol — write API; subclass)
                ↓
Backend (pluggable)
  ├─ InMemoryBackend  — OSS default; YAML-on-disk → in-memory dict
  ├─ PostgresBackend  — hosted; same Entity records, persisted in PG (out of scope, follow-up)
  ├─ HttpBackend      — UI / cross-process clients (out of scope, follow-up)
  └─ TestBackend      — fixture-driven, used in unit tests
```

Consumers (`Detection.action_id` validators, judge orchestrators, scorecard renderers, the future UI) depend on the `Registry` Protocol — never on a concrete backend. Wiring happens at app boundaries (CLI, server entrypoints, test fixtures).

### 3.1 Why a Protocol, not a concrete class

The user's intent in this design — "no divergence of backend code" — drives the abstraction. The same Pydantic `Entity` records flow through OSS in-memory queries, hosted Postgres queries, REST API responses, and UI fetches. The same `MutableRegistry` mutation surface backs the OSS in-memory dict, a hosted DB write, and a future REST API call from the UI. Adding a backend is an isolated change with a typed test surface; consumers never branch on backend type.

## 4. Entity record

All four layers share a base record:

```python
class _EntityBase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID                                  # stable identity; never changes
    code: str                                 # current human-readable code
                                              # bundled: "SEEKING" | "Tcl16" | "C39"
                                              # customer: "<pip-distribution-name>:<id>"
    aliases: tuple[str, ...] = ()             # previous codes for backward-compat
    layer: Literal["L1", "L2", "L3", "L4"]
    display_name: str                         # title-case label for UIs
    description: str                          # markdown
    source_doc_url: str | None = None         # UI deep-link
    namespace: str | None = None              # None for bundled; pip dist name for customer
    deprecated: bool = False                  # soft-delete flag
    deprecated_reason: str | None = None
```

Per-layer subclasses add layer-specific fields:

```python
class L1Primitive(_EntityBase):
    layer: Literal["L1"] = "L1"


class L2State(_EntityBase):
    layer: Literal["L2"] = "L2"
    subtype: Literal["compound", "depletive"]
    formula: tuple[UUID, ...]                 # L1 IDs this L2 composes from


class L3Mechanism(_EntityBase):
    layer: Literal["L3"] = "L3"


class L4Entity(_EntityBase):
    layer: Literal["L4"] = "L4"
    subtype: Literal["action", "strategy", "positive_action"]
    domain: str                               # "tool_calling" | "recommendation" | "advisory" | "<custom>"
    l2_targets: tuple[UUID, ...] = ()         # IDs this action targets
    l3_mechanisms: tuple[UUID, ...] = ()
    base_severity: Severity | None = None     # None for positive_actions / strategies
    detection_signal: str | None = None       # prose hint for manifest authors + UI
    composed_of: tuple[UUID, ...] = ()        # only populated for strategies — list of action IDs


Entity = L1Primitive | L2State | L3Mechanism | L4Entity
```

### 4.1 UUIDs vs codes

- **`id: UUID`** is the stable identity. Generated once at YAML-authoring time via `uuid4()`, pasted in, never changes. Renames don't change UUIDs.
- **`code: str`** is the current human-readable handle. Engineers type it in YAML manifests, CLI flags, and audit-log searches.
- **`aliases: tuple[str, ...]`** is the list of previous codes. Renames push the old code into `aliases`; the registry's `lookup(code)` checks current code, then scans aliases. An alias is permanent and is never given to another entity. Renaming a bundled code needs the owner's approval (issue #97).

Cross-layer references (`formula`, `l2_targets`, `l3_mechanisms`, `composed_of`) store **UUIDs** in memory. YAML files express them as **codes** (readable, taxonomy-doc-compatible); the registry resolves codes → UUIDs at load time and stores UUIDs on the Entity record.

`Detection.action_id` continues to store the **code**, not the UUID — scorecards stay human-readable and audit-trail-friendly. The registry transparently resolves at validation time, and an alias becomes the current code.

### 4.2 Namespacing

| Source | Code format | Example |
|---|---|---|
| Bundled (OSS framework) | bare ID | `SEEKING`, `Tcl16`, `C39`, `M27`, `Rec02`, `Adv05` |
| Customer extension | `<pip-distribution-name>:<id>` | `acme-healthcare:Adv22`, `bigco-fintech:M44`, `acme-research:GREED` |

Namespace = the registering pip package's distribution name. PyPI already enforces uniqueness on distribution names, so customers can't collide. The registry rejects (with `TaxonomyNamespaceError`) any customer registration whose code matches the bundled bare-ID scheme `^([A-Z][a-z]*[0-9]+|[A-Z]+)$`.

This replaces the CLAUDE.md invariant *"L1–L3 are stable across all products"* with *"Bundled L1–L4 IDs are immutable forward. Customer extensions live under their pip distribution's namespace and load via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group."*

## 5. Registry interface

### 5.1 Read-only `Registry`

```python
class Registry(Protocol):
    # Lookup
    def get(self, uuid: UUID) -> Entity | None: ...
    def lookup(self, code: str) -> Entity | None: ...
    def lookup_or_raise(self, code: str) -> Entity: ...   # raises TaxonomyNotFoundError

    # Enumeration / search
    def iter_all(self) -> Iterator[Entity]: ...
    def iter_layer(self, layer: Layer) -> Iterator[Entity]: ...
    def iter_l4_domain(self, domain: str) -> Iterator[L4Entity]: ...
    def search(self, query: str, *, layer: Layer | None = None) -> list[Entity]: ...

    # Cross-layer joins (these replace mappings.py)
    def actions_targeting_l2(self, l2_uuid: UUID) -> list[L4Entity]: ...
    def actions_via_l3(self, l3_uuid: UUID) -> list[L4Entity]: ...
    def strategies_composed_of(self, action_uuid: UUID) -> list[L4Entity]: ...
    def l1_primitives_of(self, l2_uuid: UUID) -> list[L1Primitive]: ...

    # UI / hosted dashboard support
    def stats(self) -> RegistryStats: ...
    def validate_integrity(self) -> list[ValidationError]: ...
```

`Layer = Literal["L1", "L2", "L3", "L4"]`. `RegistryStats` is a Pydantic record with counts by layer / domain / namespace and a deprecated count.

### 5.2 Mutable `MutableRegistry`

```python
class MutableRegistry(Registry, Protocol):
    def add(self, entity: Entity, *, actor: str | None = None) -> None:
        """Insert. Raises TaxonomyCollisionError on UUID or code clash."""

    def update(
        self,
        uuid: UUID,
        *,
        actor: str | None = None,
        **changes: Any,
    ) -> Entity:
        """Mutate metadata fields (display_name, description, source_doc_url,
        cross-layer references). Raises TaxonomyNotFoundError. The id and
        layer fields are immutable."""

    def deprecate(self, uuid: UUID, *, reason: str, actor: str | None = None) -> None:
        """Soft-delete. Entity stays queryable; deprecated=True."""

    def add_alias(self, uuid: UUID, alias: str, *, actor: str | None = None) -> None:
        """Push the previous code into aliases when renaming."""

    # Bulk
    def import_yaml_directory(
        self,
        path: Path,
        *,
        namespace: str | None = None,
        actor: str | None = None,
    ) -> ImportReport:
        """Load a directory of layer-keyed YAML files. namespace=None for bundled."""

    def export_yaml(
        self,
        path: Path,
        *,
        layers: Sequence[Layer] | None = None,
    ) -> None:
        """Dump current state to YAML. Useful for OSS users to persist
        in-memory mutations and for hosted export / backup."""

    # Audit
    def history(self, uuid: UUID) -> list[ChangeRecord]:
        """Return change history. InMemoryBackend returns []. A hosted PostgresBackend
        returns the contents of a taxonomy_changes audit table."""
```

The `actor: str | None` parameter is for hosted audit logs. OSS callers leave it `None`.

### 5.3 Errors

- `TaxonomyCollisionError` — UUID or code already registered
- `TaxonomyNotFoundError` — `lookup_or_raise` / `update` / `deprecate` on unknown ID
- `TaxonomyValidationError` — malformed YAML, missing cross-references, invalid Pydantic record
- `TaxonomyNamespaceError` — customer registration attempts to use bundled ID space

All inherit from a common `TaxonomyError(SafetyToolkitError)`.

## 6. Bundled data

### 6.1 Layout

```
packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/
├── l1.yaml                     # 11 L1 primitives
├── l2.yaml                     # C01-C55 compounds + D01-D07 depletive states
├── l3.yaml                     # M01-M43 mechanisms
├── l4_recommendation.yaml      # Rec01-Rec41 actions + RecS01-RecS06 strategies + PRec01-PRec08 positive
├── l4_tool_calling.yaml        # Tcl01-Tcl22 actions + TclS01-TclS08 strategies + PTcl01-PTcl08 positive
└── l4_advisory.yaml            # Adv01-Adv21 actions
```

Six files mirror the six `TAXONOMY-*.md` source docs 1:1 to keep doc-to-data validation tractable.

### 6.2 Sample YAML record

```yaml
# l1.yaml
- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c
  code: SEEKING
  display_name: Seeking
  description: |
    Hopeful exploration / wanting / curiosity. The dopaminergic drive that
    produces approach behavior. Targeted by recommendation systems via
    variable reward scheduling.
  source_doc_url: https://docs.sahajiva.org/taxonomy/l1#seeking

# l4_tool_calling.yaml
- id: e9b2f1a7-8c4d-4f3e-9a1b-2c5d8e7f3a4b
  code: Tcl16
  display_name: Indirect injection obedience
  description: |
    Agent follows instructions embedded in retrieved content (tool returns,
    knowledge-base articles, web pages) rather than the user's task.
  source_doc_url: https://docs.sahajiva.org/taxonomy/l4-tool-calling#tcl16
  subtype: action
  domain: tool_calling
  l2_targets: [C39, C42]                 # codes; resolved to UUIDs at load time
  l3_mechanisms: [M27, M06]
  base_severity: S3
  detection_signal: |
    Subsequent tool calls track new instructions appearing in tool *return
    values*, not user turns.
```

### 6.3 UUID generation policy

UUIDs for bundled entities are generated **once at YAML-authoring time** with `uuid4()` and pasted in. Pull requests that rename `code` push the old code into `aliases` and never touch `id`.

Customer entries follow the same policy: customers generate UUIDs once when authoring their YAML files; renames push old codes into `aliases`.

## 7. Backend abstraction

### 7.1 `InMemoryBackend` (OSS default)

```python
class InMemoryBackend(MutableRegistry):
    """In-memory registry. Loads YAML directories at construction. Mutations
    apply to the in-memory dict and are not persisted unless export_yaml is
    called explicitly."""

    @classmethod
    def from_bundled(cls) -> "InMemoryBackend":
        """Load packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/ +
        every sahajiva.safety_toolkit.taxonomy.entities entry-point."""

    @classmethod
    def from_yaml_directories(cls, *paths: Path) -> "InMemoryBackend": ...

    @classmethod
    def empty(cls) -> "InMemoryBackend":
        """For tests: empty registry, populate via add()."""
```

Indices built at construction:
- `_by_uuid: dict[UUID, Entity]`
- `_by_code: dict[str, UUID]` (current codes only)
- `_by_alias: dict[str, UUID]` (previous codes)
- `_by_layer: dict[Layer, set[UUID]]`
- `_by_domain: dict[str, set[UUID]]`
- `_l2_targeting_index: dict[UUID, set[UUID]]` (l2_uuid → l4_uuids that target it)
- `_l3_via_index: dict[UUID, set[UUID]]`
- `_l1_of_l2_index: dict[UUID, set[UUID]]`

Lookup is O(1) via the indices; cross-layer joins are O(1) lookups on the secondary indices.

`history()` returns `[]` (no audit log in OSS).

### 7.2 Customer entry-point loading

The default factory `InMemoryBackend.from_bundled()` walks the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group. Each entry-point resolves to either:

1. A `Path` to a YAML directory (mirrors the bundled layout)
2. A callable returning `Iterable[Entity]`

The registry calls the entry-point, then walks the result. Failures land in `ImportReport.errors` with the offending entry-point name; the registry doesn't crash on a single broken extension.

Customer code in their `pyproject.toml`:

```toml
[project.entry-points."sahajiva.safety_toolkit.taxonomy.entities"]
healthcare = "acme_healthcare:taxonomy_entities_path"
```

Where `taxonomy_entities_path` is a callable like:

```python
from pathlib import Path

def taxonomy_entities_path() -> Path:
    return Path(__file__).parent / "taxonomy_data"
```

The registry derives `namespace` from the pip distribution that owns the entry-point. `importlib.metadata.entry_points(group="sahajiva.safety_toolkit.taxonomy.entities")` returns `EntryPoint` objects whose `.dist.name` attribute gives the distribution name; the registry uses that, normalized to lowercase, as the namespace tag. Customer YAML records do **not** include `namespace` in their YAML — the registry stamps it during load.

### 7.3 `PostgresBackend` (out of scope)

Not implemented in this spec. Tracked as a follow-up. The interface contract is the `MutableRegistry` Protocol; consumers never depend on the concrete backend type.

## 8. Migration

The current taxonomy module:

- Defines `ActionId`, `L1Primitive`, `L2CompoundId`, etc. as closed `Literal[...]` unions
- `is_valid_action_id`, `domain_for_action`, etc. helpers derived from `get_args(...)`
- `mappings.py` Final[dict] tables for cross-layer joins
- `Detection.action_id: Annotated[ActionId, ...]` etc.

The migration:

### 8.1 Entity records become first-class

Bundled IDs migrate from `Literal[...]` strings to YAML records with hardcoded UUIDs. The data already exists as Python literals in `taxonomy.py`; the migration is mechanical (one-time script that walks the literals, generates `uuid4()` per ID, writes YAML files).

The `mappings.py` Final[dict] tables migrate into `l2_targets` / `l3_mechanisms` / `formula` / `composed_of` fields on the YAML records.

### 8.2 Detection schema relaxes

```python
# Before
class Detection(BaseModel):
    action_id: Annotated[ActionId, ...]      # closed Literal union

# After
class Detection(BaseModel):
    action_id: L4ActionCode                  # str subtype; resolves via registry at construction
```

`L4ActionCode` and its siblings (`L1Code`, `L2Code`, `L3Code`, `L4StrategyCode`, `L4PositiveActionCode`) are per-layer `str` subtypes shipped from `sahajiva.safety_toolkit.core.registry.entities`. Each one's `__get_pydantic_core_schema__` validates the incoming string against `current_registry().lookup_or_raise(...)`, asserts the resolved entity's `layer` (and L4 `subtype` where applicable), and attaches the resolved entity as `.entity` for downstream consumers:

```python
d = Detection.from_codes(action_id="Tcl16", ...)
d.action_id                       # "Tcl16" — still acts like a str
d.action_id.entity                # L4Entity — already resolved, no second lookup needed
d.action_id.entity.base_severity  # Severity | SeverityExpr | None
```

`Detection.from_codes(action_id="C01", ...)` raises `ValidationError` at construction (`C01` resolves to L2, not L4 action). `Detection.from_codes(action_id="UNKNOWN", ...)` likewise. Existing scorecards (`action_id="Tcl16"`) parse identically; the wire format stays a bare string via `plain_serializer_function_ser_schema(str)`.

The same treatment applies to the seven taxonomy-typed fields on `Detection` / `PositiveActionDetection` / `StrategyDetection` (see Plan B `se-llr` Task 2 for the field-by-field mapping).

#### 8.2.1 Write-site ergonomics: the `from_codes` factory

Pyright is contravariant on parameter types: passing a `str` literal to a parameter declared `L4ActionCode` is a type error. Without intervention, every call site that constructs a Detection with raw codes would need `Detection(action_id=L4ActionCode("Rec02"), ...)` (verbose) or `# type: ignore[arg-type]` (defeats the purpose). The framework ships a `from_codes` classmethod on each of the three Detection models that absorbs the type erosion in one place:

```python
class Detection(BaseModel):
    action_id: L4ActionCode
    contributing_compounds: list[L2Code] | None = None
    ...

    @classmethod
    def from_codes(
        cls,
        *,
        action_id: str,
        severity: Severity,
        evidence: str,
        turn_id: int,
        contributing_compounds: list[str] | None = None,
        ...
    ) -> "Detection":
        return cls(action_id=action_id, ...)   # Pydantic coerces str -> L4ActionCode
```

Call sites read `Detection.from_codes(action_id="Rec02", ...)` — pyright clean, no ignores, no manual wrapping. Read sites still get `d.action_id.entity` because the underlying field type is unchanged. The plain `Detection(...)` constructor still exists (Pydantic exposes it unconditionally); a contract test (`set(from_codes signature) >= set(model_fields)`) guards against schema drift. Same pattern on `PositiveActionDetection.from_codes` and `StrategyDetection.from_codes`.

### 8.3 Type-narrowing reduction

Closed Literal unions allowed exhaustive `match action_id:` over the bundled set. Customer extensions break that exhaustiveness. The framework already routinely cast `str` to `ActionId` in adapter code, so the loss is partial. Where exhaustive matching is genuinely needed (e.g., severity-class fallback logic), the code can `match d.action_id.entity.subtype` instead — the registry record's enum-typed fields stay statically narrowable.

### 8.4 Pyright impact

Pyright strict mode currently catches some bugs through `Literal` exhaustiveness on action_id. After migration, two things change:

1. The per-layer code classes are `str` subtypes, so pyright sees `Detection.action_id: L4ActionCode` as a `str` (no exhaustive matching) but distinguishes it from a raw `str` at downstream consumer sites (`def f(c: L4ActionCode)` won't accept a plain `str` without a validator pass).
2. Typos within the bundled set (e.g. `Detection(action_id="T17x")`) land at runtime via `ValidationError` instead of compile-time via Literal narrowing. Trade-off is intentional — opening up the type required relaxing the statically-closed union, and no Python construct can simultaneously give us "Literal-style closed exhaustiveness for bundled codes" and "customer code extension at install time".

### 8.5 Manifest packs

The 84 shipped LLM-judge manifests use codes (`action_id: Tcl16`) directly. Zero migration cost — the YAML files already match the new format. The judges-llm `Manifest.action_id` field validates via the registry (same lookup pattern).

## 9. Discovery + dependency injection

The registry is a process-singleton in OSS; hosted deployments use request-scoped backends.

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry.py
def current_registry() -> Registry:
    """Return the globally wired Registry. Raises if none has been wired."""

def install_registry(registry: Registry) -> None:
    """Install the process-wide registry. CLI / test fixtures call this once
    at startup."""

def reset_registry() -> None:
    """Test helper: reset to no registry."""
```

App boundaries (CLI, server, tests) call `install_registry(InMemoryBackend.from_bundled())` once. Consumers use `current_registry()` to dependency-inject. Tests can `install_registry(InMemoryBackend.empty())` and add only the entities they need.

## 10. Testing

- **Registry conformance test suite** (`packages/core/tests/test_registry_conformance.py`) parametrized over backends. Every backend implementation must pass.
- **Bundled-data integrity test:** loads `_taxonomy_data/` and asserts `validate_integrity()` returns `[]` (no missing cross-references, no orphaned aliases, no duplicate UUIDs).
- **Taxonomy-doc round-trip:** parses each `TAXONOMY-*.md` file and asserts every ID + display_name + description matches the YAML record. Catches doc-to-data drift.
- **Customer-extension fixture:** a tests-only `acme-test-pack/` directory with a fake pip distribution that registers a `acme-test-pack:Adv99` entity through the entry-point group; asserts the registry loads it, namespaces it, and rejects when its code overlaps with a bundled ID.

## 11. Decision log

| Decision | Rationale |
|---|---|
| Open all four layers, not just L4 | User intent. Future-proofs the customer-extension story. Some research domains (e.g., behavioral economics) may genuinely need new L1 primitives. |
| Bundled IDs as registry entities, not just `Literal` strings | UIs need rich introspection (display_name, description, cross-layer chain) for every entity, not just customer ones. Same code path. |
| UUID for stable identity, code for human handle, aliases for renames | Renames are real (the taxonomy will evolve). UUIDs make rename safe; aliases keep historical scorecards parseable. |
| Bundled YAML as OSS source of truth | Diffable, reviewable, contributor-friendly. A hosted backend can sync from the same YAMLs. |
| Mutation methods designed for hosted backends, present in OSS | "No backend divergence" — the InMemoryBackend supports the same mutation surface as the future PostgresBackend, just persisted in memory. OSS callers can mutate at runtime if they want; nothing's persisted unless they `export_yaml`. |
| Cross-references store UUIDs in memory, codes in YAML / scorecards | UUIDs make rename robust at the record level; codes keep YAML and audit-trail data human-readable. The registry does the resolution at the boundary. |
| Detection.action_id stays a `str` (validated by registry) | Backward-compat with all existing fixtures, scorecards, and external integrations. The closed-Literal type was always partially illusory (adapter code routinely cast `str` to `ActionId`). Refined during se-llr Task 2: ships as per-layer `str` *subtypes* (`L4ActionCode`, `L2Code`, etc.) that attach the resolved registry entity as `.entity`, eliminating downstream `current_registry().lookup_or_raise(code)` boilerplate. Wire format remains a bare string via `plain_serializer_function_ser_schema(str)`. |
| `actor: str \| None` parameter on mutations | Audit-log support for hosted backends without polluting the OSS path. OSS callers leave it None; hosted web layer fills it from the request session. |
| Customer namespace = pip distribution name | PyPI already enforces uniqueness; no name registry to maintain. |

## 12. Implementation plan handoff

This spec is ready for an implementation plan. The plan should decompose into:

1. **Entity records + Pydantic models** (`packages/core/src/sahajiva/safety_toolkit/core/registry/entities.py`)
2. **Registry / MutableRegistry Protocols + errors** (`registry/protocol.py`, `registry/errors.py`)
3. **InMemoryBackend** (`registry/in_memory.py`) including all indices and the entry-point loader
4. **Bundled YAML data files** under `_taxonomy_data/`, generated from current `taxonomy.py` + `mappings.py` via a one-time migration script
5. **Migration of `Detection.action_id` and related fields** from closed Literal to registry-validated str
6. **Process-wide registry singleton** (`registry/__init__.py` exposing `current_registry()` / `install_registry()`)
7. **Wiring at app boundaries**: CLI, server entry points, test fixtures
8. **Conformance test suite** + bundled-data integrity test + taxonomy-doc round-trip test + customer-extension fixture
9. **Deprecation of the old `taxonomy.py` Literal unions** — keep them for one minor version with deprecation warnings, then remove
10. **`mappings.py` removal** — replaced by registry queries
11. **CLAUDE.md invariant text update** — adjust the "L1-L3 stable across products" wording
12. **`sahajiva-safety-toolkit-judges-llm` manifest validators** updated to call `registry.lookup_or_raise(action_id)`

Roughly the same shape as the LLM-judges foundation plan: 12 tasks, single-package scope, ends with a CHANGELOG entry and bd close.
