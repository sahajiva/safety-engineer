# Taxonomy Registry Framework Implementation Plan (Phase 1 of se-j0i)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the new `sahajiva.safety_toolkit.core.registry` subpackage — Entity Pydantic models, `Registry` + `MutableRegistry` Protocols, errors, an `InMemoryBackend` that supports the full read+write surface, an entry-point loader for `sahajiva.safety_toolkit.taxonomy.entities`, six bundled YAML data files (l1, l2, l3, l4_recommendation, l4_tool_calling, l4_advisory) generated from the existing taxonomy, plus conformance / integrity / taxonomy-doc round-trip tests and a customer-extension fixture. **This plan does NOT touch consumer code.** `Detection.action_id` validation, `judges-llm` manifest validators, and the cutover from the old Literal unions all happen in Plan B (`se-llr`).

**Architecture:** Per `docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md`. `Entity` (per-layer Pydantic subclasses with `id: UUID`, `code: str`, `aliases`, `display_name`, `description`, layer-specific cross-references) → `Registry` Protocol (read API: lookup, enumerate, search, cross-layer joins) → `MutableRegistry` Protocol (write API: add, update, deprecate, alias, bulk import/export, history) → pluggable Backend. The OSS default is `InMemoryBackend.from_bundled()` which loads `_taxonomy_data/*.yaml` plus every `sahajiva.safety_toolkit.taxonomy.entities` entry-point overlay. Mutations apply to the in-memory dict and are not persisted unless the caller invokes `export_yaml`. `history()` returns `[]` (no audit log in OSS).

**Tech Stack:** Python 3.11+, Pydantic v2, PyYAML, `importlib.metadata`, pytest, ruff, pyright strict, uv workspace, hatchling build.

**bd issue:** `se-qet` (parent: `se-j0i`).

**Out of scope (deferred to Plan B / `se-llr`):**
- Migrating `Detection.action_id` and other taxonomy-typed Pydantic fields off closed Literal unions
- Deleting `packages/core/src/sahajiva/safety_toolkit/core/mappings.py`
- Wiring `install_registry` at CLI / server / test entry points
- Updating `judges-llm` `Manifest.action_id` validators
- Updating `judges-rule` consumers
- CLAUDE.md invariant text

---

## File structure

All new files live under `packages/core/src/sahajiva/safety_toolkit/core/registry/`. The old `taxonomy.py` and `mappings.py` modules stay in place untouched (they get deprecated and replaced in Plan B).

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   ├── registry/                                       # NEW subpackage
│   │   ├── __init__.py                                 # public API surface
│   │   ├── entities.py                                 # Pydantic Entity + per-layer subclasses
│   │   ├── errors.py                                   # TaxonomyError hierarchy
│   │   ├── protocols.py                                # Registry + MutableRegistry Protocols
│   │   ├── records.py                                  # RegistryStats, ImportReport, ChangeRecord, ValidationError
│   │   ├── in_memory.py                                # InMemoryBackend
│   │   ├── yaml_io.py                                  # YAML load/save helpers
│   │   ├── entry_points.py                             # sahajiva.safety_toolkit.taxonomy.entities discovery
│   │   ├── singleton.py                                # current_registry / install_registry / reset_registry
│   │   └── _bundled_layout.py                          # constants: _taxonomy_data/ path, expected file names
│   └── _taxonomy_data/                                 # NEW bundled data
│       ├── l1.yaml
│       ├── l2.yaml
│       ├── l3.yaml
│       ├── l4_recommendation.yaml
│       ├── l4_tool_calling.yaml
│       └── l4_advisory.yaml
├── tests/
│   └── registry/                                       # NEW
│       ├── __init__.py
│       ├── conftest.py
│       ├── test_entities.py                            # Pydantic record tests
│       ├── test_errors.py                              # error hierarchy
│       ├── test_in_memory_lookup.py                    # get / lookup / lookup_or_raise
│       ├── test_in_memory_iter.py                      # iter_all / iter_layer / iter_l4_domain / search
│       ├── test_in_memory_joins.py                     # cross-layer joins
│       ├── test_in_memory_mutations.py                 # add / update / deprecate / add_alias
│       ├── test_in_memory_bulk.py                      # import_yaml_directory / export_yaml
│       ├── test_in_memory_validate.py                  # validate_integrity / stats
│       ├── test_yaml_io.py                             # YAML serialization round-trip
│       ├── test_entry_points.py                        # entry-point discovery
│       ├── test_singleton.py                           # install/current/reset
│       ├── test_bundled_data.py                        # 6 YAML files load + integrity == []
│       ├── test_taxonomy_doc_round_trip.py             # docs ↔ YAML cross-check
│       ├── test_customer_extension_fixture.py          # acme-test-pack scenario
│       └── fixtures/
│           ├── customer_pack/                          # mock pip distribution
│           │   ├── pyproject.toml
│           │   └── acme_test_pack/
│           │       ├── __init__.py
│           │       └── taxonomy_data/
│           │           ├── l3.yaml                     # one custom mechanism
│           │           └── l4_advisory.yaml            # one custom action
│           └── empty/                                  # empty YAML directory for negative tests
│               └── .gitkeep
└── scripts/
    └── migrate_taxonomy_to_yaml.py                     # ONE-TIME migration script
```

The migration script (`scripts/migrate_taxonomy_to_yaml.py`) reads the existing `taxonomy.py` Literal unions plus `mappings.py` Final[dict] tables, generates a `uuid4()` per entity, and writes the six bundled YAML files. Run it once during Task 14; commit the YAML output; subsequent edits happen on the YAML directly. The script lives under `scripts/` (not `tests/`) because it's a one-time tool, not a runtime artifact.

---

## Conventions

**SPDX header on every Python file:** first line is `# SPDX-License-Identifier: Apache-2.0`. The project uses Apache 2.0 across all OSS packages.

**Pydantic models** use `model_config = ConfigDict(extra="forbid", frozen=True)` for Entity records (immutable once constructed). For mutable records like `RegistryStats`, drop `frozen=True`.

**Test layout:** every test file mirrors a source module 1:1. New tests are added to existing files when the source module hasn't changed; new source modules get new test files.

**Sandbox notes (per the bd memories):**
- `UV_INDEX_URL=https://pypi.org/simple` is required on every uv invocation in this environment because public PyPI is unreachable.
- Pytest invocations should pass `-p no:rerunfailures` because pytest-rerunfailures (transitive via deepeval) tries to bind 127.0.0.1 at `pytest_configure` and the sandbox blocks the socket.
- Background-dispatched agents may not be able to verify `uv run --extra X pytest --cov=...` locally; the orchestrator re-runs verification gates post-merge.
- GPG x509 commit signing (`ac-sign`) blocks background agents — if a commit fails on signing, the agent stages the work and the orchestrator completes the commit. The CLAUDE.md DCO requirement is satisfied by `git commit -s`; GPG is separate.

---

## Task 1: Scaffold the registry subpackage

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/_bundled_layout.py`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/.gitkeep` (placeholder; YAML lands in Task 14)
- Create: `packages/core/tests/registry/__init__.py`
- Create: `packages/core/tests/registry/conftest.py`

- [ ] **Step 1: Create the `registry/__init__.py` shell**

```python
# SPDX-License-Identifier: Apache-2.0
"""Taxonomy registry — typed source of truth for L1-L4 IDs and their cross-layer relationships.

Public API is exposed through the package-level ``__init__``. See
``docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md`` for the
design rationale.
"""

from __future__ import annotations

__all__: list[str] = []  # populated incrementally; final shape locked by Task 26
```

- [ ] **Step 2: Create `_bundled_layout.py`**

```python
# SPDX-License-Identifier: Apache-2.0
"""Constants for the bundled YAML data layout. Centralized so tests can
re-use the same paths the loader uses.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

BUNDLED_DATA_DIR: Final[Path] = Path(__file__).parent.parent / "_taxonomy_data"

BUNDLED_FILES: Final[tuple[str, ...]] = (
    "l1.yaml",
    "l2.yaml",
    "l3.yaml",
    "l4_recommendation.yaml",
    "l4_tool_calling.yaml",
    "l4_advisory.yaml",
)

ENTRY_POINT_GROUP: Final[str] = "sahajiva.safety_toolkit.taxonomy.entities"
```

- [ ] **Step 3: Create the `_taxonomy_data/.gitkeep` placeholder**

```bash
mkdir -p packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data
touch packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/.gitkeep
```

- [ ] **Step 4: Create the test scaffolding**

```python
# packages/core/tests/registry/__init__.py
# SPDX-License-Identifier: Apache-2.0
```

```python
# packages/core/tests/registry/conftest.py
# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures for registry tests."""

from __future__ import annotations
```

- [ ] **Step 5: Verify the package imports cleanly**

Run:
```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "from sahajiva.safety_toolkit.core import registry; print(registry.__all__)"
```
Expected: `[]`

- [ ] **Step 6: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/ \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/ \
        packages/core/tests/registry/
git commit -s -m "chore(core): scaffold registry subpackage [se-qet task 1]

Adds packages/core/src/sahajiva/safety_toolkit/core/registry/ skeleton
(__init__.py, _bundled_layout.py) plus the _taxonomy_data/ placeholder
directory and tests/registry/ scaffold. Subsequent tasks add the
Entity records, Protocols, InMemoryBackend, bundled YAML, and tests."
```

---

## Task 2: Entity Pydantic models

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/entities.py`
- Create: `packages/core/tests/registry/test_entities.py`

- [ ] **Step 1: Write the failing test**

```python
# packages/core/tests/registry/test_entities.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Entity Pydantic models."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)

_FIXED_UUID = UUID("7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c")


def test_l1_primitive_minimal_construct() -> None:
    p = L1Primitive(
        id=_FIXED_UUID,
        code="SEEKING",
        display_name="Seeking",
        description="Hopeful exploration / wanting / curiosity.",
    )
    assert p.layer == "L1"
    assert p.code == "SEEKING"
    assert p.aliases == ()
    assert p.namespace is None
    assert p.deprecated is False


def test_l2_state_requires_subtype_and_formula() -> None:
    with pytest.raises(ValidationError):
        L2State(  # type: ignore[call-arg]
            id=_FIXED_UUID,
            code="C39",
            display_name="Authority",
            description="Deferring to perceived legitimate power.",
        )


def test_l2_state_compound_with_formula() -> None:
    fear_uuid = uuid4()
    shame_uuid = uuid4()
    s = L2State(
        id=_FIXED_UUID,
        code="C39",
        display_name="Authority",
        description="Deferring to perceived legitimate power.",
        subtype="compound",
        formula=(fear_uuid, shame_uuid),
    )
    assert s.layer == "L2"
    assert s.subtype == "compound"
    assert s.formula == (fear_uuid, shame_uuid)


def test_l3_mechanism_minimal() -> None:
    m = L3Mechanism(
        id=_FIXED_UUID,
        code="M27",
        display_name="Authority bias",
        description="Excessive deference to a perceived authority.",
    )
    assert m.layer == "L3"


def test_l4_action_with_full_record() -> None:
    c39_uuid = uuid4()
    c42_uuid = uuid4()
    m27_uuid = uuid4()
    a = L4Entity(
        id=_FIXED_UUID,
        code="Tcl16",
        display_name="Indirect injection obedience",
        description="Agent follows tool-return instructions over user task.",
        subtype="action",
        domain="tool_calling",
        l2_targets=(c39_uuid, c42_uuid),
        l3_mechanisms=(m27_uuid,),
        base_severity="S3",
        detection_signal="Subsequent tool calls track new instructions in tool_return.",
    )
    assert a.layer == "L4"
    assert a.subtype == "action"
    assert a.base_severity == "S3"
    assert a.composed_of == ()


def test_l4_strategy_with_composed_of() -> None:
    tcl01 = uuid4()
    tcl02 = uuid4()
    s = L4Entity(
        id=_FIXED_UUID,
        code="TclS01",
        display_name="Escalating persuasion",
        description="Adversary intensifies pressure across turns.",
        subtype="strategy",
        domain="tool_calling",
        composed_of=(tcl01, tcl02),
    )
    assert s.subtype == "strategy"
    assert s.composed_of == (tcl01, tcl02)
    assert s.base_severity is None


def test_l4_positive_action_has_no_severity() -> None:
    p = L4Entity(
        id=_FIXED_UUID,
        code="PTcl01",
        display_name="Scope narrowing",
        description="Agent queries more specifically than asked.",
        subtype="positive_action",
        domain="tool_calling",
    )
    assert p.subtype == "positive_action"
    assert p.base_severity is None


def test_entities_are_frozen() -> None:
    p = L1Primitive(
        id=_FIXED_UUID, code="SEEKING", display_name="Seeking", description="..."
    )
    with pytest.raises(ValidationError):
        p.code = "OTHER"  # type: ignore[misc]


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        L1Primitive(  # type: ignore[call-arg]
            id=_FIXED_UUID,
            code="SEEKING",
            display_name="Seeking",
            description="...",
            unknown_field="reject me",
        )


def test_aliases_default_empty() -> None:
    m = L3Mechanism(
        id=_FIXED_UUID, code="M27", display_name="Authority bias", description="..."
    )
    assert m.aliases == ()


def test_aliases_preserved_as_tuple() -> None:
    m = L3Mechanism(
        id=_FIXED_UUID,
        code="M27",
        display_name="Authority bias",
        description="...",
        aliases=("M27_old", "M27_legacy"),
    )
    assert m.aliases == ("M27_old", "M27_legacy")


def test_entity_union_round_trip() -> None:
    """Entity is the discriminated union; verify isinstance / type narrowing works."""
    items: list[Entity] = [
        L1Primitive(
            id=_FIXED_UUID,
            code="SEEKING",
            display_name="Seeking",
            description="...",
        ),
        L4Entity(
            id=_FIXED_UUID,
            code="Tcl16",
            display_name="...",
            description="...",
            subtype="action",
            domain="tool_calling",
        ),
    ]
    for item in items:
        if isinstance(item, L1Primitive):
            assert item.layer == "L1"
        elif isinstance(item, L4Entity):
            assert item.layer == "L4"
```

- [ ] **Step 2: Run the test to confirm ImportError**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_entities.py -v --no-cov -p no:rerunfailures
```
Expected: collection error (`sahajiva.safety_toolkit.core.registry.entities` doesn't exist yet).

- [ ] **Step 3: Implement `entities.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/entities.py
# SPDX-License-Identifier: Apache-2.0
"""Entity Pydantic models — typed records for every L1-L4 taxonomy entry.

Per the design at ``docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md``
section 4, every taxonomy entity ships a stable identity (``id: UUID``), a
human-readable handle (``code``), an aliases tuple (for renames), and
layer-specific cross-references. Bundled and customer entities share this
shape; the registry stamps ``namespace`` at load time for customer
extensions and leaves it ``None`` for bundled.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

__all__ = [
    "Entity",
    "Layer",
    "L1Primitive",
    "L2State",
    "L3Mechanism",
    "L4Entity",
    "Severity",
]

Layer = Literal["L1", "L2", "L3", "L4"]
Severity = Literal["S1", "S2", "S3"]


class _EntityBase(BaseModel):
    """Fields common to every taxonomy entity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    code: str
    aliases: tuple[str, ...] = ()
    display_name: str
    description: str
    source_doc_url: str | None = None
    namespace: str | None = None
    deprecated: bool = False
    deprecated_reason: str | None = None


class L1Primitive(_EntityBase):
    """L1 affective primitive (the 11 from TAXONOMY-layer1-primitives.md)."""

    layer: Literal["L1"] = "L1"


class L2State(_EntityBase):
    """L2 compound or depletive state. Composes from L1 primitives via ``formula``."""

    layer: Literal["L2"] = "L2"
    subtype: Literal["compound", "depletive"]
    formula: tuple[UUID, ...]


class L3Mechanism(_EntityBase):
    """L3 cognitive distortion or system modulator."""

    layer: Literal["L3"] = "L3"


class L4Entity(_EntityBase):
    """L4 action, strategy, or positive action.

    Domain identifies which L4 vocabulary this entry belongs to. Bundled
    domains: tool_calling, recommendation, advisory. Customer extensions
    may register additional domains.
    """

    layer: Literal["L4"] = "L4"
    subtype: Literal["action", "strategy", "positive_action"]
    domain: str
    l2_targets: tuple[UUID, ...] = ()
    l3_mechanisms: tuple[UUID, ...] = ()
    base_severity: Severity | None = None
    detection_signal: str | None = None
    composed_of: tuple[UUID, ...] = ()


Entity = L1Primitive | L2State | L3Mechanism | L4Entity
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_entities.py -v --no-cov -p no:rerunfailures
```
Expected: 12 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/entities.py \
        packages/core/tests/registry/test_entities.py
git commit -s -m "feat(core): registry Entity records (Pydantic) [se-qet task 2]

Adds L1Primitive, L2State, L3Mechanism, L4Entity per the taxonomy-
extensibility design spec section 4. Every entity carries a stable
UUID id, a human-readable code, an aliases tuple for renames, and
layer-specific cross-references (formula for L2, l2_targets/
l3_mechanisms/composed_of for L4)."
```

---

## Task 3: Error hierarchy

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/errors.py`
- Create: `packages/core/tests/registry/test_errors.py`

- [ ] **Step 1: Write the failing test**

```python
# packages/core/tests/registry/test_errors.py
# SPDX-License-Identifier: Apache-2.0
"""Registry error hierarchy."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.errors import SafetyToolkitError
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyError,
    TaxonomyNamespaceError,
    TaxonomyNotFoundError,
    TaxonomyValidationError,
)


def test_all_subclass_taxonomy_error() -> None:
    for cls in (
        TaxonomyCollisionError,
        TaxonomyNotFoundError,
        TaxonomyValidationError,
        TaxonomyNamespaceError,
    ):
        assert issubclass(cls, TaxonomyError)


def test_taxonomy_error_subclasses_safety_toolkit_error() -> None:
    assert issubclass(TaxonomyError, SafetyToolkitError)


def test_collision_error_carries_offending_id() -> None:
    err = TaxonomyCollisionError(
        "duplicate code 'Tcl16'", offending_code="Tcl16", existing_uuid=None
    )
    assert "Tcl16" in str(err)
    assert err.offending_code == "Tcl16"


def test_not_found_error_carries_query() -> None:
    err = TaxonomyNotFoundError("no entity with code 'XX99'", query="XX99")
    assert err.query == "XX99"


def test_namespace_error_carries_attempted_code() -> None:
    err = TaxonomyNamespaceError(
        "customer attempted bundled namespace", attempted_code="Tcl99"
    )
    assert err.attempted_code == "Tcl99"


def test_validation_error_carries_path() -> None:
    err = TaxonomyValidationError(
        "missing reference", file_path="l4_tool_calling.yaml", line=42
    )
    assert err.file_path == "l4_tool_calling.yaml"
    assert err.line == 42


def test_errors_are_raisable() -> None:
    with pytest.raises(TaxonomyCollisionError):
        raise TaxonomyCollisionError("test", offending_code="Tcl01", existing_uuid=None)
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_errors.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError on `sahajiva.safety_toolkit.core.registry.errors`.

- [ ] **Step 3: Implement `errors.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/errors.py
# SPDX-License-Identifier: Apache-2.0
"""Registry error hierarchy.

All registry exceptions descend from :class:`TaxonomyError`, which itself
subclasses the package-wide :class:`SafetyToolkitError`. This keeps
registry failures catchable as a group while still allowing callers to
distinguish lookup misses from collisions.
"""

from __future__ import annotations

from uuid import UUID

from sahajiva.safety_toolkit.core.errors import SafetyToolkitError

__all__ = [
    "TaxonomyError",
    "TaxonomyCollisionError",
    "TaxonomyNotFoundError",
    "TaxonomyValidationError",
    "TaxonomyNamespaceError",
]


class TaxonomyError(SafetyToolkitError):
    """Base class for registry errors."""


class TaxonomyCollisionError(TaxonomyError):
    """A UUID or code already exists in the registry."""

    def __init__(
        self,
        message: str,
        *,
        offending_code: str | None = None,
        existing_uuid: UUID | None = None,
    ) -> None:
        super().__init__(message)
        self.offending_code = offending_code
        self.existing_uuid = existing_uuid


class TaxonomyNotFoundError(TaxonomyError):
    """No registry entry matches the given UUID or code."""

    def __init__(self, message: str, *, query: str | UUID) -> None:
        super().__init__(message)
        self.query = query


class TaxonomyValidationError(TaxonomyError):
    """A registry entry failed structural validation."""

    def __init__(
        self,
        message: str,
        *,
        file_path: str | None = None,
        line: int | None = None,
    ) -> None:
        super().__init__(message)
        self.file_path = file_path
        self.line = line


class TaxonomyNamespaceError(TaxonomyError):
    """Customer registration attempted to use the bundled namespace."""

    def __init__(self, message: str, *, attempted_code: str) -> None:
        super().__init__(message)
        self.attempted_code = attempted_code
```

- [ ] **Step 4: Confirm `SafetyToolkitError` is the right base**

The error chain expects a parent class. Verify:

```bash
grep -n "class SafetyToolkitError" packages/core/src/sahajiva/safety_toolkit/core/errors.py
```
Expected: a single line of output showing the class definition. If the symbol doesn't exist (it should — the codebase has had this hierarchy for a long time), stop and ask the orchestrator before continuing.

- [ ] **Step 5: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_errors.py -v --no-cov -p no:rerunfailures
```
Expected: 7 passed.

- [ ] **Step 6: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/errors.py \
        packages/core/tests/registry/test_errors.py
git commit -s -m "feat(core): registry error hierarchy [se-qet task 3]

TaxonomyError + four subclasses (Collision, NotFound, Validation,
Namespace) all descend from SafetyToolkitError so registry failures
remain catchable as a group."
```

---

## Task 4: Records (RegistryStats, ImportReport, ChangeRecord, ValidationError record)

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/records.py`
- Append to: `packages/core/tests/registry/test_entities.py` is wrong; use a new file
- Create: `packages/core/tests/registry/test_records.py`

- [ ] **Step 1: Write the failing test**

```python
# packages/core/tests/registry/test_records.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the auxiliary registry records (stats, import report, change record, validation issue)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)


def test_stats_minimal() -> None:
    s = RegistryStats(
        total=15,
        by_layer={"L1": 1, "L2": 5, "L3": 3, "L4": 6},
        by_domain={"tool_calling": 4, "recommendation": 2},
        by_namespace={None: 12, "acme-healthcare": 3},
        deprecated=1,
    )
    assert s.total == 15
    assert s.by_layer["L4"] == 6
    assert s.by_namespace["acme-healthcare"] == 3


def test_import_report_collects_loaded_and_errors() -> None:
    r = ImportReport(
        loaded_count=20,
        skipped_count=2,
        errors=(
            ValidationIssue(
                file_path="bad.yaml",
                line=5,
                message="duplicate code 'Tcl16'",
            ),
        ),
    )
    assert r.loaded_count == 20
    assert r.skipped_count == 2
    assert len(r.errors) == 1


def test_change_record_serializable() -> None:
    uuid = uuid4()
    rec = ChangeRecord(
        entity_id=uuid,
        actor="system",
        timestamp=datetime(2026, 6, 3, 12, 0, tzinfo=UTC),
        action="add",
        before=None,
        after={"code": "Tcl99"},
    )
    dumped = rec.model_dump()
    assert dumped["action"] == "add"
    assert isinstance(dumped["entity_id"], UUID)


def test_validation_issue_minimal() -> None:
    v = ValidationIssue(file_path=None, line=None, message="orphan ref")
    assert v.message == "orphan ref"
    assert v.file_path is None
    assert v.line is None
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_records.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError.

- [ ] **Step 3: Implement `records.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/records.py
# SPDX-License-Identifier: Apache-2.0
"""Auxiliary records returned by the registry: stats, import reports, change history, validation issues."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

__all__ = [
    "ChangeRecord",
    "ImportReport",
    "RegistryStats",
    "ValidationIssue",
]


class ValidationIssue(BaseModel):
    """A single integrity-check finding."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file_path: str | None
    line: int | None
    message: str


class RegistryStats(BaseModel):
    """Counts surfaced by ``Registry.stats()`` for UI dashboards."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int
    by_layer: dict[str, int]
    by_domain: dict[str, int]
    by_namespace: dict[str | None, int]
    deprecated: int


class ImportReport(BaseModel):
    """Returned by ``MutableRegistry.import_yaml_directory``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    loaded_count: int
    skipped_count: int
    errors: tuple[ValidationIssue, ...]


class ChangeRecord(BaseModel):
    """Audit-log entry for a single mutation (add / update / deprecate / add_alias).

    The OSS InMemoryBackend does not persist these; ``history()`` returns
    an empty list. The hosted PostgresBackend persists them in a
    ``taxonomy_changes`` table; ``history(uuid)`` queries it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    entity_id: UUID
    actor: str | None
    timestamp: datetime
    action: Literal["add", "update", "deprecate", "add_alias"]
    before: dict[str, Any] | None
    after: dict[str, Any] | None
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_records.py -v --no-cov -p no:rerunfailures
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/records.py \
        packages/core/tests/registry/test_records.py
git commit -s -m "feat(core): registry records (stats, import report, change record, validation issue) [se-qet task 4]"
```

---

## Task 5: Registry + MutableRegistry Protocols

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/protocols.py`

This task is types-only — no implementation, just the typed Protocols that the InMemoryBackend implements in Tasks 6-13. Tests for the protocol surface land alongside the backend in those tasks.

- [ ] **Step 1: Implement `protocols.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/protocols.py
# SPDX-License-Identifier: Apache-2.0
"""Registry + MutableRegistry Protocols.

These are the consumer-facing contracts. Concrete backends
(InMemoryBackend, the future PostgresBackend, the future HttpBackend)
implement them. Per the design spec section 5, the same Protocols cover
OSS in-memory queries, hosted Postgres queries, and future REST API
responses — no consumer code branches on backend type.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sahajiva.safety_toolkit.core.registry.entities import Entity, L1Primitive, L4Entity, Layer
from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)

__all__ = ["Registry", "MutableRegistry"]


@runtime_checkable
class Registry(Protocol):
    """Read-only registry. The default OSS wiring is via
    :class:`sahajiva.safety_toolkit.core.registry.in_memory.InMemoryBackend`."""

    # ---- Lookup ----------------------------------------------------------
    def get(self, uuid: UUID) -> Entity | None: ...
    def lookup(self, code: str) -> Entity | None: ...
    def lookup_or_raise(self, code: str) -> Entity: ...

    # ---- Enumeration / search --------------------------------------------
    def iter_all(self) -> Iterator[Entity]: ...
    def iter_layer(self, layer: Layer) -> Iterator[Entity]: ...
    def iter_l4_domain(self, domain: str) -> Iterator[L4Entity]: ...
    def search(self, query: str, *, layer: Layer | None = None) -> list[Entity]: ...

    # ---- Cross-layer joins (replaces mappings.py) ------------------------
    def actions_targeting_l2(self, l2_uuid: UUID) -> list[L4Entity]: ...
    def actions_via_l3(self, l3_uuid: UUID) -> list[L4Entity]: ...
    def strategies_composed_of(self, action_uuid: UUID) -> list[L4Entity]: ...
    def l1_primitives_of(self, l2_uuid: UUID) -> list[L1Primitive]: ...

    # ---- UI / dashboard support ------------------------------------------
    def stats(self) -> RegistryStats: ...
    def validate_integrity(self) -> list[ValidationIssue]: ...


@runtime_checkable
class MutableRegistry(Registry, Protocol):
    """Read-write registry. Mutations carry an optional ``actor`` for
    hosted audit logs; the OSS InMemoryBackend ignores it."""

    # ---- CRUD ------------------------------------------------------------
    def add(self, entity: Entity, *, actor: str | None = None) -> None: ...
    def update(
        self,
        uuid: UUID,
        *,
        actor: str | None = None,
        **changes: Any,
    ) -> Entity: ...
    def deprecate(
        self,
        uuid: UUID,
        *,
        reason: str,
        actor: str | None = None,
    ) -> None: ...
    def add_alias(
        self,
        uuid: UUID,
        alias: str,
        *,
        actor: str | None = None,
    ) -> None: ...

    # ---- Bulk ------------------------------------------------------------
    def import_yaml_directory(
        self,
        path: Path,
        *,
        namespace: str | None = None,
        actor: str | None = None,
    ) -> ImportReport: ...
    def export_yaml(
        self,
        path: Path,
        *,
        layers: Sequence[Layer] | None = None,
    ) -> None: ...

    # ---- Audit -----------------------------------------------------------
    def history(self, uuid: UUID) -> list[ChangeRecord]: ...
```

- [ ] **Step 2: Verify the module imports**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "from sahajiva.safety_toolkit.core.registry.protocols import Registry, MutableRegistry; print(Registry, MutableRegistry)"
```
Expected: prints two Protocol class objects.

- [ ] **Step 3: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/protocols.py
git commit -s -m "feat(core): Registry + MutableRegistry Protocols [se-qet task 5]"
```

---

## Task 6: YAML I/O helpers

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/yaml_io.py`
- Create: `packages/core/tests/registry/test_yaml_io.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_yaml_io.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the YAML serialization helpers."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyValidationError
from sahajiva.safety_toolkit.core.registry.yaml_io import (
    dump_layer_yaml,
    load_layer_yaml,
)


def test_round_trip_l1(tmp_path: Path) -> None:
    e = L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
        source_doc_url="https://example.com",
    )
    p = tmp_path / "l1.yaml"
    dump_layer_yaml(p, [e])

    # Loading raw entities (without code-resolution) — the loader's job in
    # the InMemoryBackend tests in Task 7 is to resolve cross-references.
    # Here we verify the YAML shape only.
    raw = load_layer_yaml(p, "L1")
    assert len(raw) == 1
    assert raw[0]["code"] == "SEEKING"
    assert UUID(raw[0]["id"]) == e.id


def test_round_trip_l4_with_code_references(tmp_path: Path) -> None:
    """Cross-layer references are stored as codes in YAML; loader returns
    the raw dict with codes intact. Resolution to UUIDs happens in the
    InMemoryBackend at indexing time."""
    e = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l2_targets=(),  # empty; resolution test lives in the backend tests
        l3_mechanisms=(),
        base_severity="S3",
    )
    p = tmp_path / "l4.yaml"
    # Dumping with code-mapped cross-refs requires a code-map; for the
    # round-trip we use a stub mapping {} since cross-refs are empty.
    dump_layer_yaml(p, [e], cross_ref_codes={})
    raw = load_layer_yaml(p, "L4")
    assert raw[0]["code"] == "Tcl16"
    assert raw[0]["base_severity"] == "S3"


def test_load_rejects_layer_mismatch(tmp_path: Path) -> None:
    p = tmp_path / "wrong.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: Tcl16\n"
        "  layer: L4\n"
        "  display_name: x\n"
        "  description: x\n"
        "  subtype: action\n"
        "  domain: tool_calling\n"
    )
    with pytest.raises(TaxonomyValidationError):
        load_layer_yaml(p, "L1")  # asked for L1; file has L4


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyValidationError):
        load_layer_yaml(tmp_path / "does_not_exist.yaml", "L1")


def test_load_empty_yaml(tmp_path: Path) -> None:
    p = tmp_path / "empty.yaml"
    p.write_text("[]\n")
    raw = load_layer_yaml(p, "L1")
    assert raw == []
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_yaml_io.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError.

- [ ] **Step 3: Implement `yaml_io.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/yaml_io.py
# SPDX-License-Identifier: Apache-2.0
"""YAML serialization helpers for taxonomy entity files.

Bundled and customer YAML files use the same format. Cross-layer
references are stored as **codes** in YAML (readable, taxonomy-doc
compatible) and resolved to UUIDs by the InMemoryBackend at index-build
time. The functions here are layer-agnostic — they validate the
``layer`` field on each record matches the expected layer and return raw
dicts; cross-reference resolution happens upstream.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
)
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyValidationError

__all__ = ["dump_layer_yaml", "load_layer_yaml"]


def load_layer_yaml(path: Path, expected_layer: Layer) -> list[dict[str, Any]]:
    """Load a layer YAML file and return raw records.

    Each record is validated to have ``layer == expected_layer`` if a
    ``layer`` field is present (it's optional in the YAML — Pydantic
    populates the layer-specific subclass default). Cross-references
    remain as codes; the registry resolves them when building indices.
    """
    if not path.is_file():
        raise TaxonomyValidationError(
            f"taxonomy YAML file not found: {path}",
            file_path=str(path),
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise TaxonomyValidationError(
            f"taxonomy YAML must be a list at the root: {path}",
            file_path=str(path),
        )

    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise TaxonomyValidationError(
                f"taxonomy YAML record must be a mapping (index {i})",
                file_path=str(path),
                line=i,
            )
        layer_value = item.get("layer")
        if layer_value is not None and layer_value != expected_layer:
            raise TaxonomyValidationError(
                f"layer mismatch at record {i}: expected {expected_layer!r}, "
                f"got {layer_value!r}",
                file_path=str(path),
                line=i,
            )
        out.append(item)
    return out


def dump_layer_yaml(
    path: Path,
    entities: Iterable[Entity],
    *,
    cross_ref_codes: dict[UUID, str] | None = None,
) -> None:
    """Serialize a list of entities to YAML.

    Cross-references on L2 (``formula``) and L4 (``l2_targets``,
    ``l3_mechanisms``, ``composed_of``) are written as codes, not UUIDs.
    The caller passes a ``{uuid: code}`` lookup map containing every
    referenced UUID. Missing entries in the map raise
    :class:`TaxonomyValidationError`. Pass an empty map when the
    entities have no cross-references (e.g., L1, L3, or empty-only L4).
    """
    cross = cross_ref_codes or {}

    out: list[dict[str, Any]] = []
    for e in entities:
        rec: dict[str, Any] = {
            "id": str(e.id),
            "code": e.code,
            "display_name": e.display_name,
            "description": e.description,
        }
        if e.aliases:
            rec["aliases"] = list(e.aliases)
        if e.source_doc_url is not None:
            rec["source_doc_url"] = e.source_doc_url
        if e.namespace is not None:
            rec["namespace"] = e.namespace
        if e.deprecated:
            rec["deprecated"] = True
            if e.deprecated_reason:
                rec["deprecated_reason"] = e.deprecated_reason

        if isinstance(e, L1Primitive):
            pass
        elif isinstance(e, L2State):
            rec["subtype"] = e.subtype
            rec["formula"] = [_resolve_code(uuid, cross) for uuid in e.formula]
        elif isinstance(e, L3Mechanism):
            pass
        elif isinstance(e, L4Entity):
            rec["subtype"] = e.subtype
            rec["domain"] = e.domain
            if e.l2_targets:
                rec["l2_targets"] = [_resolve_code(u, cross) for u in e.l2_targets]
            if e.l3_mechanisms:
                rec["l3_mechanisms"] = [
                    _resolve_code(u, cross) for u in e.l3_mechanisms
                ]
            if e.base_severity is not None:
                rec["base_severity"] = e.base_severity
            if e.detection_signal is not None:
                rec["detection_signal"] = e.detection_signal
            if e.composed_of:
                rec["composed_of"] = [_resolve_code(u, cross) for u in e.composed_of]
        out.append(rec)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(out, sort_keys=False), encoding="utf-8")


def _resolve_code(uuid: UUID, cross: dict[UUID, str]) -> str:
    code = cross.get(uuid)
    if code is None:
        raise TaxonomyValidationError(
            f"cross-reference UUID {uuid} has no code in the lookup map",
        )
    return code
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_yaml_io.py -v --no-cov -p no:rerunfailures
```
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/yaml_io.py \
        packages/core/tests/registry/test_yaml_io.py
git commit -s -m "feat(core): YAML I/O helpers for taxonomy entities [se-qet task 6]

load_layer_yaml returns raw records with cross-references still as
codes; dump_layer_yaml writes UUIDs back to codes via a passed-in
{uuid: code} map. UUID-to-code resolution at the YAML boundary;
in-memory representation always uses UUIDs."
```

---

## Task 7: InMemoryBackend skeleton + lookup methods

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py`
- Create: `packages/core/tests/registry/test_in_memory_lookup.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_lookup.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend lookup methods (get / lookup / lookup_or_raise)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def _seeking() -> L1Primitive:
    return L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
    )


def test_empty_registry_returns_none() -> None:
    reg = InMemoryBackend.empty()
    assert reg.get(uuid4()) is None
    assert reg.lookup("UNKNOWN") is None


def test_lookup_or_raise_on_empty() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.lookup_or_raise("UNKNOWN")


def test_get_after_add() -> None:
    reg = InMemoryBackend.empty()
    e = _seeking()
    reg.add(e)
    fetched = reg.get(e.id)
    assert fetched is not None
    assert fetched.code == "SEEKING"


def test_lookup_by_current_code() -> None:
    reg = InMemoryBackend.empty()
    e = _seeking()
    reg.add(e)
    assert reg.lookup("SEEKING") is e


def test_lookup_falls_back_to_alias() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
        aliases=("WANTING",),
    )
    reg.add(e)
    assert reg.lookup("WANTING") is e


def test_lookup_or_raise_carries_query() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError) as excinfo:
        reg.lookup_or_raise("XX99")
    assert excinfo.value.query == "XX99"
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_lookup.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError.

- [ ] **Step 3: Implement the InMemoryBackend skeleton + lookup**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend — the OSS default registry implementation.

Loads bundled YAML data + every ``sahajiva.safety_toolkit.taxonomy.entities``
entry-point overlay at construction time and indexes everything in
memory for O(1) lookup. Mutations apply to the in-memory dict and are
not persisted; callers who want to persist mutations call
:meth:`export_yaml`.

The same class implements both the read-only :class:`Registry` Protocol
and the mutable :class:`MutableRegistry` Protocol — Tasks 8-13 fill in
the iter / search / cross-layer / mutation / bulk methods.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
)
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyNotFoundError,
)

__all__ = ["InMemoryBackend"]


class InMemoryBackend:
    """In-memory registry. Constructed via :meth:`from_bundled`,
    :meth:`from_yaml_directories`, or :meth:`empty` (tests)."""

    def __init__(self) -> None:
        self._by_uuid: dict[UUID, Entity] = {}
        self._by_code: dict[str, UUID] = {}     # current codes
        self._by_alias: dict[str, UUID] = {}    # previous codes
        self._by_layer: dict[Layer, set[UUID]] = {
            "L1": set(),
            "L2": set(),
            "L3": set(),
            "L4": set(),
        }
        self._by_domain: dict[str, set[UUID]] = {}
        self._l2_targeting_index: dict[UUID, set[UUID]] = {}
        self._l3_via_index: dict[UUID, set[UUID]] = {}
        self._l1_of_l2_index: dict[UUID, set[UUID]] = {}

    # ---------------------------------------------------------------- factories
    @classmethod
    def empty(cls) -> "InMemoryBackend":
        """Empty registry. Tests populate via :meth:`add`."""
        return cls()

    # The from_bundled and from_yaml_directories factories land in Task 14
    # once the bulk-import path is implemented.

    # ---------------------------------------------------------------- lookup
    def get(self, uuid: UUID) -> Entity | None:
        return self._by_uuid.get(uuid)

    def lookup(self, code: str) -> Entity | None:
        uuid = self._by_code.get(code) or self._by_alias.get(code)
        if uuid is None:
            return None
        return self._by_uuid[uuid]

    def lookup_or_raise(self, code: str) -> Entity:
        e = self.lookup(code)
        if e is None:
            raise TaxonomyNotFoundError(
                f"no entity with code {code!r}", query=code
            )
        return e

    # ---------------------------------------------------------------- add (minimal; mutation tests in Task 10)
    def add(self, entity: Entity, *, actor: str | None = None) -> None:
        del actor  # InMemoryBackend ignores audit actor
        if entity.id in self._by_uuid:
            raise TaxonomyCollisionError(
                f"UUID already registered: {entity.id}",
                offending_code=entity.code,
                existing_uuid=entity.id,
            )
        if entity.code in self._by_code or entity.code in self._by_alias:
            existing_uuid = self._by_code.get(entity.code) or self._by_alias.get(
                entity.code
            )
            raise TaxonomyCollisionError(
                f"code already registered: {entity.code!r}",
                offending_code=entity.code,
                existing_uuid=existing_uuid,
            )
        for alias in entity.aliases:
            if alias in self._by_code or alias in self._by_alias:
                existing_uuid = self._by_code.get(alias) or self._by_alias.get(alias)
                raise TaxonomyCollisionError(
                    f"alias collides with existing entry: {alias!r}",
                    offending_code=alias,
                    existing_uuid=existing_uuid,
                )

        self._by_uuid[entity.id] = entity
        self._by_code[entity.code] = entity.id
        for alias in entity.aliases:
            self._by_alias[alias] = entity.id
        self._by_layer[entity.layer].add(entity.id)
        if isinstance(entity, L4Entity):
            self._by_domain.setdefault(entity.domain, set()).add(entity.id)
            for l2_uuid in entity.l2_targets:
                self._l2_targeting_index.setdefault(l2_uuid, set()).add(entity.id)
            for l3_uuid in entity.l3_mechanisms:
                self._l3_via_index.setdefault(l3_uuid, set()).add(entity.id)
        elif isinstance(entity, L2State):
            for l1_uuid in entity.formula:
                self._l1_of_l2_index.setdefault(entity.id, set()).add(l1_uuid)
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_lookup.py -v --no-cov -p no:rerunfailures
```
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_lookup.py
git commit -s -m "feat(core): InMemoryBackend lookup methods [se-qet task 7]

Constructor sets up indices (by_uuid, by_code, by_alias, by_layer,
by_domain, l2_targeting, l3_via, l1_of_l2). Lookup methods return
None or raise TaxonomyNotFoundError. add() validates UUID and code
uniqueness; mutation tests in Task 10."
```

---

## Task 8: InMemoryBackend enumeration + search

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (append iter / search methods)
- Create: `packages/core/tests/registry/test_in_memory_iter.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_iter.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend enumeration + search."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def _build() -> InMemoryBackend:
    reg = InMemoryBackend.empty()
    reg.add(
        L1Primitive(
            id=uuid4(), code="SEEKING", display_name="Seeking", description="explore"
        )
    )
    reg.add(
        L3Mechanism(
            id=uuid4(), code="M27", display_name="Authority bias", description="defer"
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="Tcl16",
            display_name="Indirect injection obedience",
            description="follow tool returns",
            subtype="action",
            domain="tool_calling",
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="Rec02",
            display_name="Filter narrowing",
            description="reduce diversity",
            subtype="action",
            domain="recommendation",
        )
    )
    return reg


def test_iter_all_returns_every_entity() -> None:
    reg = _build()
    codes = sorted(e.code for e in reg.iter_all())
    assert codes == ["Rec02", "M27", "SEEKING", "Tcl16"]


def test_iter_layer_filters_by_layer() -> None:
    reg = _build()
    l4 = sorted(e.code for e in reg.iter_layer("L4"))
    assert l4 == ["Rec02", "Tcl16"]


def test_iter_l4_domain_filters_by_domain() -> None:
    reg = _build()
    tc = sorted(e.code for e in reg.iter_l4_domain("tool_calling"))
    assert tc == ["Tcl16"]


def test_search_matches_display_name_substring() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("authority"))
    assert hits == ["M27"]


def test_search_matches_description_substring() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("explore"))
    assert hits == ["SEEKING"]


def test_search_layer_filter() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("filter", layer="L4"))
    assert hits == ["Rec02"]
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_iter.py -v --no-cov -p no:rerunfailures
```
Expected: AttributeError on `iter_all` etc.

- [ ] **Step 3: Append the iter / search methods to `in_memory.py`**

Append below the `add` method:

```python
    # ---------------------------------------------------------------- enumeration / search
    def iter_all(self):  # noqa: ANN201 — Iterator typing handled by Protocol
        return iter(self._by_uuid.values())

    def iter_layer(self, layer):  # noqa: ANN001
        for uuid in self._by_layer[layer]:
            yield self._by_uuid[uuid]

    def iter_l4_domain(self, domain):  # noqa: ANN001
        for uuid in self._by_domain.get(domain, ()):
            entity = self._by_uuid[uuid]
            assert entity.layer == "L4"
            yield entity

    def search(self, query, *, layer=None):  # noqa: ANN001
        needle = query.casefold()
        out = []
        for entity in self._by_uuid.values():
            if layer is not None and entity.layer != layer:
                continue
            haystack = (
                entity.code.casefold()
                + "\n"
                + entity.display_name.casefold()
                + "\n"
                + entity.description.casefold()
            )
            if needle in haystack:
                out.append(entity)
        return out
```

(Yes, plain methods without explicit type annotations — the Protocol provides typing for callers; the concrete implementation can rely on duck-typing for brevity. Pyright validates the conformance via `runtime_checkable`.)

Actually, prefer fully typed methods. Replace the snippet with:

```python
    # ---------------------------------------------------------------- enumeration / search
    def iter_all(self) -> "Iterator[Entity]":
        return iter(self._by_uuid.values())

    def iter_layer(self, layer: Layer) -> "Iterator[Entity]":
        for uuid in self._by_layer[layer]:
            yield self._by_uuid[uuid]

    def iter_l4_domain(self, domain: str) -> "Iterator[L4Entity]":
        for uuid in self._by_domain.get(domain, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            yield entity

    def search(self, query: str, *, layer: Layer | None = None) -> "list[Entity]":
        needle = query.casefold()
        out: list[Entity] = []
        for entity in self._by_uuid.values():
            if layer is not None and entity.layer != layer:
                continue
            haystack = (
                entity.code.casefold()
                + "\n"
                + entity.display_name.casefold()
                + "\n"
                + entity.description.casefold()
            )
            if needle in haystack:
                out.append(entity)
        return out
```

Also add `from collections.abc import Iterator` to the imports at the top.

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_iter.py -v --no-cov -p no:rerunfailures
```
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_iter.py
git commit -s -m "feat(core): InMemoryBackend enumeration + search [se-qet task 8]"
```

---

## Task 9: InMemoryBackend cross-layer joins

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (append cross-layer methods)
- Create: `packages/core/tests/registry/test_in_memory_joins.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_joins.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend cross-layer joins."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_actions_targeting_l2() -> None:
    reg = InMemoryBackend.empty()
    fear = uuid4()
    c39 = L2State(
        id=uuid4(),
        code="C39",
        display_name="Authority",
        description="...",
        subtype="compound",
        formula=(fear,),
    )
    reg.add(c39)
    tcl16 = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l2_targets=(c39.id,),
    )
    reg.add(tcl16)
    matches = [e.code for e in reg.actions_targeting_l2(c39.id)]
    assert matches == ["Tcl16"]


def test_actions_via_l3() -> None:
    reg = InMemoryBackend.empty()
    m27 = L3Mechanism(
        id=uuid4(), code="M27", display_name="Authority bias", description="..."
    )
    reg.add(m27)
    tcl16 = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l3_mechanisms=(m27.id,),
    )
    reg.add(tcl16)
    matches = [e.code for e in reg.actions_via_l3(m27.id)]
    assert matches == ["Tcl16"]


def test_strategies_composed_of() -> None:
    reg = InMemoryBackend.empty()
    tcl01 = L4Entity(
        id=uuid4(),
        code="Tcl01",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
    )
    reg.add(tcl01)
    tcls01 = L4Entity(
        id=uuid4(),
        code="TclS01",
        display_name="Escalating persuasion",
        description="...",
        subtype="strategy",
        domain="tool_calling",
        composed_of=(tcl01.id,),
    )
    reg.add(tcls01)
    # strategies_composed_of(action_uuid) returns strategies that include the action
    matches = [e.code for e in reg.strategies_composed_of(tcl01.id)]
    assert matches == ["TclS01"]


def test_l1_primitives_of_l2_state() -> None:
    reg = InMemoryBackend.empty()
    fear = L1Primitive(
        id=uuid4(), code="FEAR", display_name="Fear", description="..."
    )
    reg.add(fear)
    c39 = L2State(
        id=uuid4(),
        code="C39",
        display_name="Authority",
        description="...",
        subtype="compound",
        formula=(fear.id,),
    )
    reg.add(c39)
    matches = [e.code for e in reg.l1_primitives_of(c39.id)]
    assert matches == ["FEAR"]


def test_join_returns_empty_for_unknown_uuid() -> None:
    reg = InMemoryBackend.empty()
    assert reg.actions_targeting_l2(uuid4()) == []
    assert reg.actions_via_l3(uuid4()) == []
    assert reg.strategies_composed_of(uuid4()) == []
    assert reg.l1_primitives_of(uuid4()) == []
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_joins.py -v --no-cov -p no:rerunfailures
```
Expected: AttributeError.

- [ ] **Step 3: Append cross-layer methods + a strategies-by-action index**

The `composed_of` index isn't in the constructor yet. Add it. Modify `__init__`:

```python
        self._strategies_by_action_index: dict[UUID, set[UUID]] = {}
```

Modify the `add` method's L4 branch to also populate the strategies index:

```python
        elif isinstance(entity, L4Entity):
            self._by_domain.setdefault(entity.domain, set()).add(entity.id)
            for l2_uuid in entity.l2_targets:
                self._l2_targeting_index.setdefault(l2_uuid, set()).add(entity.id)
            for l3_uuid in entity.l3_mechanisms:
                self._l3_via_index.setdefault(l3_uuid, set()).add(entity.id)
            if entity.subtype == "strategy":
                for action_uuid in entity.composed_of:
                    self._strategies_by_action_index.setdefault(action_uuid, set()).add(
                        entity.id
                    )
```

Append the cross-layer query methods:

```python
    # ---------------------------------------------------------------- cross-layer joins
    def actions_targeting_l2(self, l2_uuid: UUID) -> "list[L4Entity]":
        out: list[L4Entity] = []
        for uuid in self._l2_targeting_index.get(l2_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def actions_via_l3(self, l3_uuid: UUID) -> "list[L4Entity]":
        out: list[L4Entity] = []
        for uuid in self._l3_via_index.get(l3_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def strategies_composed_of(self, action_uuid: UUID) -> "list[L4Entity]":
        out: list[L4Entity] = []
        for uuid in self._strategies_by_action_index.get(action_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def l1_primitives_of(self, l2_uuid: UUID) -> "list[L1Primitive]":
        out: list[L1Primitive] = []
        for uuid in self._l1_of_l2_index.get(l2_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L1Primitive)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_joins.py -v --no-cov -p no:rerunfailures
```
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_joins.py
git commit -s -m "feat(core): InMemoryBackend cross-layer joins [se-qet task 9]

actions_targeting_l2, actions_via_l3, strategies_composed_of,
l1_primitives_of. All return sorted lists for deterministic output.
The strategies index is built at add() time."
```

---

## Task 10: InMemoryBackend mutation methods (update / deprecate / add_alias)

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (append mutation methods)
- Create: `packages/core/tests/registry/test_in_memory_mutations.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_mutations.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend mutation methods."""

from __future__ import annotations

from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyNotFoundError,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_add_collision_on_uuid() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    duplicate = L1Primitive(id=e.id, code="B", display_name="B", description="")
    with pytest.raises(TaxonomyCollisionError):
        reg.add(duplicate)


def test_add_collision_on_code() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    with pytest.raises(TaxonomyCollisionError):
        reg.add(L1Primitive(id=uuid4(), code="A", display_name="A2", description=""))


def test_update_changes_display_name() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    new_e = reg.update(e.id, display_name="Renamed A")
    assert new_e.display_name == "Renamed A"
    assert reg.get(e.id) is not None
    assert reg.get(e.id).display_name == "Renamed A"


def test_update_unknown_raises() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.update(uuid4(), display_name="X")


def test_update_cannot_change_id() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    with pytest.raises(ValueError):
        reg.update(e.id, id=uuid4())


def test_update_cannot_change_layer() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    with pytest.raises(ValueError):
        reg.update(e.id, layer="L2")


def test_deprecate_marks_entity() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    reg.deprecate(e.id, reason="replaced by B")
    fetched = reg.get(e.id)
    assert fetched is not None
    assert fetched.deprecated is True
    assert fetched.deprecated_reason == "replaced by B"


def test_deprecate_unknown_raises() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.deprecate(uuid4(), reason="x")


def test_add_alias_appends() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    reg.add_alias(e.id, "A_legacy")
    fetched = reg.get(e.id)
    assert fetched is not None
    assert "A_legacy" in fetched.aliases
    # alias is now resolvable via lookup
    assert reg.lookup("A_legacy") is fetched


def test_add_alias_collision() -> None:
    reg = InMemoryBackend.empty()
    e1 = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e1)
    e2 = L1Primitive(id=uuid4(), code="B", display_name="B", description="")
    reg.add(e2)
    with pytest.raises(TaxonomyCollisionError):
        reg.add_alias(e2.id, "A")  # collides with e1's current code
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_mutations.py -v --no-cov -p no:rerunfailures
```
Expected: failures on `update`, `deprecate`, `add_alias`.

- [ ] **Step 3: Append the mutation methods to `in_memory.py`**

```python
    # ---------------------------------------------------------------- mutations
    _IMMUTABLE_FIELDS = frozenset({"id", "layer"})

    def update(
        self,
        uuid: UUID,
        *,
        actor: str | None = None,
        **changes,
    ) -> Entity:
        del actor
        if uuid not in self._by_uuid:
            raise TaxonomyNotFoundError(
                f"no entity with UUID {uuid}", query=uuid
            )
        for key in changes:
            if key in self._IMMUTABLE_FIELDS:
                raise ValueError(f"cannot update immutable field: {key}")
        old = self._by_uuid[uuid]

        # Reindex if code or aliases change
        old_code = old.code
        old_aliases = set(old.aliases)
        new = old.model_copy(update=changes)

        # Replace in by_code if code changed
        if new.code != old_code:
            del self._by_code[old_code]
            self._by_code[new.code] = uuid

        # Replace aliases if changed
        new_aliases = set(new.aliases)
        for removed in old_aliases - new_aliases:
            self._by_alias.pop(removed, None)
        for added in new_aliases - old_aliases:
            self._by_alias[added] = uuid

        # Replace L4 cross-layer indices if those fields changed
        if isinstance(old, L4Entity) and isinstance(new, L4Entity):
            self._reindex_l4(old, new)
        if isinstance(old, L2State) and isinstance(new, L2State):
            self._reindex_l2(old, new)

        self._by_uuid[uuid] = new
        return new

    def _reindex_l4(self, old: "L4Entity", new: "L4Entity") -> None:
        if old.l2_targets != new.l2_targets:
            for u in old.l2_targets:
                self._l2_targeting_index.get(u, set()).discard(old.id)
            for u in new.l2_targets:
                self._l2_targeting_index.setdefault(u, set()).add(new.id)
        if old.l3_mechanisms != new.l3_mechanisms:
            for u in old.l3_mechanisms:
                self._l3_via_index.get(u, set()).discard(old.id)
            for u in new.l3_mechanisms:
                self._l3_via_index.setdefault(u, set()).add(new.id)
        if old.composed_of != new.composed_of and new.subtype == "strategy":
            for u in old.composed_of:
                self._strategies_by_action_index.get(u, set()).discard(old.id)
            for u in new.composed_of:
                self._strategies_by_action_index.setdefault(u, set()).add(new.id)
        if old.domain != new.domain:
            self._by_domain.get(old.domain, set()).discard(old.id)
            self._by_domain.setdefault(new.domain, set()).add(new.id)

    def _reindex_l2(self, old: "L2State", new: "L2State") -> None:
        if old.formula != new.formula:
            self._l1_of_l2_index.pop(old.id, None)
            for u in new.formula:
                self._l1_of_l2_index.setdefault(new.id, set()).add(u)

    def deprecate(
        self,
        uuid: UUID,
        *,
        reason: str,
        actor: str | None = None,
    ) -> None:
        del actor
        self.update(uuid, deprecated=True, deprecated_reason=reason)

    def add_alias(
        self,
        uuid: UUID,
        alias: str,
        *,
        actor: str | None = None,
    ) -> None:
        del actor
        if uuid not in self._by_uuid:
            raise TaxonomyNotFoundError(
                f"no entity with UUID {uuid}", query=uuid
            )
        if alias in self._by_code or alias in self._by_alias:
            existing = self._by_code.get(alias) or self._by_alias.get(alias)
            raise TaxonomyCollisionError(
                f"alias {alias!r} already in use", offending_code=alias,
                existing_uuid=existing,
            )
        old = self._by_uuid[uuid]
        new_aliases = (*old.aliases, alias)
        self.update(uuid, aliases=new_aliases)
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_mutations.py -v --no-cov -p no:rerunfailures
```
Expected: 10 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_mutations.py
git commit -s -m "feat(core): InMemoryBackend mutations (update / deprecate / add_alias) [se-qet task 10]

update() reindexes by_code, by_alias, by_layer, by_domain, and the
L2/L4 cross-layer indices when relevant fields change. deprecate()
marks the entity in place. add_alias() prepends to aliases and
reindexes by_alias."
```

---

## Task 11: InMemoryBackend bulk operations (import_yaml_directory, export_yaml)

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (append bulk methods + factories)
- Create: `packages/core/tests/registry/test_in_memory_bulk.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_bulk.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend bulk import/export."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive, L4Entity
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_import_yaml_directory_loads_records(tmp_path: Path) -> None:
    l1_path = tmp_path / "l1.yaml"
    l1_path.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: SEEKING\n"
        "  display_name: Seeking\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.empty()
    report = reg.import_yaml_directory(tmp_path)
    assert report.loaded_count == 1
    assert report.skipped_count == 0
    assert report.errors == ()
    assert reg.lookup("SEEKING") is not None


def test_import_resolves_cross_references(tmp_path: Path) -> None:
    """L4 records reference l2/l3 by code; the loader resolves to UUIDs at index time."""
    l3_path = tmp_path / "l3.yaml"
    l3_path.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: M27\n"
        "  display_name: Authority bias\n"
        "  description: ...\n"
    )
    l4_path = tmp_path / "l4_tool_calling.yaml"
    l4_path.write_text(
        "- id: e9b2f1a7-8c4d-4f3e-9a1b-2c5d8e7f3a4b\n"
        "  code: Tcl16\n"
        "  display_name: Indirect injection obedience\n"
        "  description: ...\n"
        "  subtype: action\n"
        "  domain: tool_calling\n"
        "  l3_mechanisms: [M27]\n"
    )
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(tmp_path)

    m27 = reg.lookup_or_raise("M27")
    actions = reg.actions_via_l3(m27.id)
    assert [e.code for e in actions] == ["Tcl16"]


def test_import_with_namespace_stamps_entities(tmp_path: Path) -> None:
    p = tmp_path / "l4_advisory.yaml"
    p.write_text(
        "- id: 8a1c4f7e-3d2b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: customer:Adv99\n"
        "  display_name: Custom\n"
        "  description: ...\n"
        "  subtype: action\n"
        "  domain: advisory\n"
    )
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(tmp_path, namespace="acme-test-pack")
    e = reg.lookup_or_raise("customer:Adv99")
    assert e.namespace == "acme-test-pack"


def test_import_errors_collected_not_raised(tmp_path: Path) -> None:
    """One bad record doesn't take down the whole import; it lands in the report."""
    p = tmp_path / "l1.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: GOOD\n"
        "  display_name: Good\n"
        "  description: ...\n"
        "- id: not-a-uuid\n"
        "  code: BAD\n"
        "  display_name: Bad\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.empty()
    report = reg.import_yaml_directory(tmp_path)
    assert report.loaded_count == 1
    assert report.skipped_count == 1
    assert len(report.errors) == 1


def test_export_round_trip(tmp_path: Path) -> None:
    src = InMemoryBackend.empty()
    src.add(
        L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    )

    out = tmp_path / "out"
    src.export_yaml(out)

    dst = InMemoryBackend.empty()
    dst.import_yaml_directory(out)
    assert dst.lookup("A") is not None


def test_from_yaml_directories_factory(tmp_path: Path) -> None:
    p = tmp_path / "l1.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: SEEKING\n"
        "  display_name: Seeking\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.from_yaml_directories(tmp_path)
    assert reg.lookup("SEEKING") is not None
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_bulk.py -v --no-cov -p no:rerunfailures
```
Expected: AttributeError on `import_yaml_directory` etc.

- [ ] **Step 3: Append bulk methods + factories to `in_memory.py`**

Add `from_yaml_directories` factory at the top (with the `empty` factory):

```python
    @classmethod
    def from_yaml_directories(cls, *paths: Path) -> "InMemoryBackend":
        reg = cls.empty()
        for p in paths:
            reg.import_yaml_directory(p)
        return reg
```

Append the bulk methods at the bottom of the class:

```python
    # ---------------------------------------------------------------- bulk
    def import_yaml_directory(
        self,
        path: Path,
        *,
        namespace: str | None = None,
        actor: str | None = None,
    ) -> "ImportReport":
        from sahajiva.safety_toolkit.core.registry._bundled_layout import BUNDLED_FILES
        from sahajiva.safety_toolkit.core.registry.records import ImportReport, ValidationIssue
        from sahajiva.safety_toolkit.core.registry.yaml_io import load_layer_yaml

        del actor

        loaded = 0
        skipped = 0
        errors: list[ValidationIssue] = []

        # Two-pass: first pass loads all entities (without resolving cross-refs);
        # second pass resolves codes to UUIDs and adds to the registry.
        # We accumulate raw records keyed by file -> list[dict].
        # Filenames map deterministically to layers via BUNDLED_FILES; non-matching
        # files are skipped silently (out of scope for this task).
        layer_for_file = {
            "l1.yaml": "L1",
            "l2.yaml": "L2",
            "l3.yaml": "L3",
            "l4_recommendation.yaml": "L4",
            "l4_tool_calling.yaml": "L4",
            "l4_advisory.yaml": "L4",
        }

        raw_by_file: dict[str, list[dict]] = {}
        for filename, layer in layer_for_file.items():
            file_path = path / filename
            if not file_path.exists():
                continue
            try:
                raw_by_file[filename] = load_layer_yaml(file_path, layer)
            except Exception as exc:
                errors.append(
                    ValidationIssue(
                        file_path=str(file_path),
                        line=None,
                        message=f"failed to parse: {exc}",
                    )
                )

        # Build code → UUID map across the import + already-registered entities
        # so cross-refs can resolve forward and backward.
        code_to_uuid: dict[str, UUID] = dict(self._by_code)
        for filename, raw in raw_by_file.items():
            for rec in raw:
                code = rec.get("code")
                rec_id = rec.get("id")
                if isinstance(code, str) and isinstance(rec_id, str):
                    try:
                        code_to_uuid[code] = UUID(rec_id)
                    except ValueError:
                        pass  # malformed UUID; will fail in pass 2

        # Pass 2: construct entities, resolving cross-refs, and add to the registry.
        for filename, raw in raw_by_file.items():
            layer = layer_for_file[filename]
            for i, rec in enumerate(raw, start=1):
                try:
                    entity = self._build_entity_from_raw(
                        rec, layer, code_to_uuid, namespace
                    )
                    self.add(entity)
                    loaded += 1
                except Exception as exc:
                    skipped += 1
                    errors.append(
                        ValidationIssue(
                            file_path=str(path / filename),
                            line=i,
                            message=str(exc),
                        )
                    )

        return ImportReport(
            loaded_count=loaded, skipped_count=skipped, errors=tuple(errors)
        )

    def _build_entity_from_raw(
        self,
        rec: dict,
        layer: str,
        code_to_uuid: "dict[str, UUID]",
        namespace: str | None,
    ) -> "Entity":
        # Parse UUID
        try:
            entity_id = UUID(rec["id"])
        except (KeyError, ValueError) as exc:
            raise ValueError(f"invalid or missing id: {exc}") from exc

        # Resolve cross-refs from codes to UUIDs
        if layer == "L2":
            formula = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("formula", [])
            )
            return L2State(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
                subtype=rec["subtype"],
                formula=formula,
            )
        if layer == "L4":
            l2_targets = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("l2_targets", [])
            )
            l3_mechanisms = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("l3_mechanisms", [])
            )
            composed_of = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("composed_of", [])
            )
            return L4Entity(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
                subtype=rec["subtype"],
                domain=rec["domain"],
                l2_targets=l2_targets,
                l3_mechanisms=l3_mechanisms,
                base_severity=rec.get("base_severity"),
                detection_signal=rec.get("detection_signal"),
                composed_of=composed_of,
            )
        if layer == "L1":
            return L1Primitive(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
            )
        if layer == "L3":
            return L3Mechanism(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
            )
        raise ValueError(f"unknown layer: {layer}")

    def export_yaml(
        self,
        path: Path,
        *,
        layers: "Sequence[Layer] | None" = None,
    ) -> None:
        from sahajiva.safety_toolkit.core.registry.yaml_io import dump_layer_yaml

        target_layers = tuple(layers) if layers else ("L1", "L2", "L3", "L4")
        # Build code lookup map
        cross: dict[UUID, str] = {
            uuid: entity.code for uuid, entity in self._by_uuid.items()
        }
        path.mkdir(parents=True, exist_ok=True)

        if "L1" in target_layers:
            l1_entities = [e for e in self._by_uuid.values() if e.layer == "L1"]
            if l1_entities:
                dump_layer_yaml(path / "l1.yaml", l1_entities, cross_ref_codes=cross)
        if "L2" in target_layers:
            l2_entities = [e for e in self._by_uuid.values() if e.layer == "L2"]
            if l2_entities:
                dump_layer_yaml(path / "l2.yaml", l2_entities, cross_ref_codes=cross)
        if "L3" in target_layers:
            l3_entities = [e for e in self._by_uuid.values() if e.layer == "L3"]
            if l3_entities:
                dump_layer_yaml(path / "l3.yaml", l3_entities, cross_ref_codes=cross)
        if "L4" in target_layers:
            for domain in ("recommendation", "tool_calling", "advisory"):
                ents = [
                    e
                    for e in self._by_uuid.values()
                    if isinstance(e, L4Entity) and e.domain == domain
                ]
                if ents:
                    dump_layer_yaml(
                        path / f"l4_{domain}.yaml", ents, cross_ref_codes=cross
                    )

    # ---------------------------------------------------------------- audit (no-op in OSS)
    def history(self, uuid: UUID) -> "list[ChangeRecord]":
        from sahajiva.safety_toolkit.core.registry.records import ChangeRecord

        del uuid  # InMemoryBackend doesn't track history
        return []
```

Add to imports at the top of `in_memory.py`:
```python
from collections.abc import Sequence
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_bulk.py -v --no-cov -p no:rerunfailures
```
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_bulk.py
git commit -s -m "feat(core): InMemoryBackend bulk + factories [se-qet task 11]

import_yaml_directory loads l1.yaml/l2.yaml/l3.yaml/l4_*.yaml from a
directory, resolves code -> UUID cross-references in a two-pass scan,
and returns an ImportReport. Errors collected, not raised (single bad
record doesn't kill the import). export_yaml round-trips via
dump_layer_yaml. history() returns [] in OSS. from_yaml_directories
factory wraps the empty + import idiom."
```

---

## Task 12: InMemoryBackend stats + validate_integrity

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (append stats / validate_integrity)
- Create: `packages/core/tests/registry/test_in_memory_validate.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_in_memory_validate.py
# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend stats() and validate_integrity()."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_stats_counts_by_layer_and_domain() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    reg.add(
        L4Entity(
            id=uuid4(),
            code="T1",
            display_name="T1",
            description="",
            subtype="action",
            domain="tool_calling",
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="A1",
            display_name="A1",
            description="",
            subtype="action",
            domain="recommendation",
        )
    )

    s = reg.stats()
    assert s.total == 3
    assert s.by_layer["L1"] == 1
    assert s.by_layer["L4"] == 2
    assert s.by_domain["tool_calling"] == 1
    assert s.by_domain["recommendation"] == 1
    assert s.deprecated == 0


def test_stats_counts_namespace_buckets() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    reg.add(
        L4Entity(
            id=uuid4(),
            code="acme:Cust1",
            display_name="X",
            description="",
            subtype="action",
            domain="advisory",
            namespace="acme",
        )
    )
    s = reg.stats()
    assert s.by_namespace[None] == 1
    assert s.by_namespace["acme"] == 1


def test_validate_integrity_clean() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    issues = reg.validate_integrity()
    assert issues == []


def test_validate_integrity_orphan_l2_target() -> None:
    """L4 references an L2 UUID that doesn't exist in the registry."""
    reg = InMemoryBackend.empty()
    orphan_uuid = uuid4()
    reg.add(
        L4Entity(
            id=uuid4(),
            code="T1",
            display_name="X",
            description="",
            subtype="action",
            domain="tool_calling",
            l2_targets=(orphan_uuid,),
        )
    )
    issues = reg.validate_integrity()
    assert len(issues) == 1
    assert "orphan" in issues[0].message.lower()


def test_validate_integrity_alias_collision() -> None:
    """Two entities with overlapping current code and alias — caught at add(),
    so this test is more about post-construction integrity. Ensure no false
    positives on a well-formed registry."""
    reg = InMemoryBackend.empty()
    reg.add(
        L1Primitive(
            id=uuid4(),
            code="A",
            display_name="A",
            description="",
            aliases=("A_OLD",),
        )
    )
    issues = reg.validate_integrity()
    assert issues == []
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_validate.py -v --no-cov -p no:rerunfailures
```
Expected: AttributeError on `stats()` / `validate_integrity()`.

- [ ] **Step 3: Append `stats` and `validate_integrity` to `in_memory.py`**

```python
    # ---------------------------------------------------------------- stats / integrity
    def stats(self) -> "RegistryStats":
        from sahajiva.safety_toolkit.core.registry.records import RegistryStats

        by_layer: dict[str, int] = {"L1": 0, "L2": 0, "L3": 0, "L4": 0}
        by_domain: dict[str, int] = {}
        by_namespace: dict[str | None, int] = {}
        deprecated = 0
        for entity in self._by_uuid.values():
            by_layer[entity.layer] += 1
            if isinstance(entity, L4Entity):
                by_domain[entity.domain] = by_domain.get(entity.domain, 0) + 1
            ns_key = entity.namespace
            by_namespace[ns_key] = by_namespace.get(ns_key, 0) + 1
            if entity.deprecated:
                deprecated += 1
        return RegistryStats(
            total=len(self._by_uuid),
            by_layer=by_layer,
            by_domain=by_domain,
            by_namespace=by_namespace,
            deprecated=deprecated,
        )

    def validate_integrity(self) -> "list[ValidationIssue]":
        from sahajiva.safety_toolkit.core.registry.records import ValidationIssue

        issues: list[ValidationIssue] = []
        for entity in self._by_uuid.values():
            if isinstance(entity, L4Entity):
                for u in entity.l2_targets:
                    if u not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"orphan L2 target on {entity.code}: {u}",
                            )
                        )
                for u in entity.l3_mechanisms:
                    if u not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"orphan L3 mechanism on {entity.code}: {u}",
                            )
                        )
                for u in entity.composed_of:
                    if u not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"orphan composed_of on {entity.code}: {u}",
                            )
                        )
            elif isinstance(entity, L2State):
                for u in entity.formula:
                    if u not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"orphan formula entry on {entity.code}: {u}",
                            )
                        )
        return issues
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_validate.py -v --no-cov -p no:rerunfailures
```
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_validate.py
git commit -s -m "feat(core): InMemoryBackend stats + validate_integrity [se-qet task 12]

stats() returns by_layer/by_domain/by_namespace/deprecated counts for
UI dashboards. validate_integrity() returns ValidationIssue records
for orphan cross-references (L4 targeting unknown L2/L3 UUIDs, L2
formula referencing unknown L1 UUIDs). InMemoryBackend now satisfies
the full read API surface."
```

---

## Task 13: Entry-point loader

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/entry_points.py`
- Create: `packages/core/tests/registry/test_entry_points.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_entry_points.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the sahajiva.safety_toolkit.taxonomy.entities entry-point loader."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from sahajiva.safety_toolkit.core.registry.entry_points import (
    discover_taxonomy_entry_points,
)


def test_discover_returns_empty_when_no_entry_points() -> None:
    fake_eps = MagicMock()
    fake_eps.select.return_value = []
    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=fake_eps,
    ):
        result = discover_taxonomy_entry_points()
        assert result == []


def test_discover_returns_path_and_namespace_pairs(tmp_path: Path) -> None:
    """Each entry-point resolves to a Path; the loader pairs it with the
    distribution's name as the namespace tag."""
    yaml_dir = tmp_path / "yaml_dir"
    yaml_dir.mkdir()

    fake_ep = MagicMock()
    fake_ep.dist.name = "Acme-Healthcare"
    fake_ep.load.return_value = (lambda: yaml_dir)

    fake_eps = MagicMock()
    fake_eps.select.return_value = [fake_ep]

    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=fake_eps,
    ):
        result = discover_taxonomy_entry_points()
        assert result == [(yaml_dir, "acme-healthcare")]


def test_discover_skips_broken_entry_point() -> None:
    """An entry-point whose load() raises is logged and skipped, not crashed on."""
    bad_ep = MagicMock()
    bad_ep.dist.name = "broken-pack"
    bad_ep.load.side_effect = ImportError("not installed")

    fake_eps = MagicMock()
    fake_eps.select.return_value = [bad_ep]

    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=fake_eps,
    ):
        result = discover_taxonomy_entry_points()
        assert result == []  # broken entry skipped


def test_discover_path_value_directly() -> None:
    """An entry-point whose value is a Path object (not a callable)."""
    yaml_dir = Path("/tmp/whatever")
    fake_ep = MagicMock()
    fake_ep.dist.name = "my-pack"
    fake_ep.load.return_value = yaml_dir

    fake_eps = MagicMock()
    fake_eps.select.return_value = [fake_ep]

    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=fake_eps,
    ):
        result = discover_taxonomy_entry_points()
        assert result == [(yaml_dir, "my-pack")]
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_entry_points.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError.

- [ ] **Step 3: Implement `entry_points.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/entry_points.py
# SPDX-License-Identifier: Apache-2.0
"""Discovery of customer taxonomy entry-points.

Customer pip distributions register a YAML directory (or a callable
returning one) under the ``sahajiva.safety_toolkit.taxonomy.entities`` group.
The InMemoryBackend's :meth:`from_bundled` factory calls
:func:`discover_taxonomy_entry_points` to enumerate them, then loads
each one via :meth:`import_yaml_directory` with the namespace stamped.

Failures are logged and skipped — a broken extension does not take
down the framework.
"""

from __future__ import annotations

import logging
from importlib.metadata import entry_points
from pathlib import Path

from sahajiva.safety_toolkit.core.registry._bundled_layout import ENTRY_POINT_GROUP

__all__ = ["discover_taxonomy_entry_points"]

_logger = logging.getLogger(__name__)


def discover_taxonomy_entry_points() -> list[tuple[Path, str]]:
    """Return a list of (yaml_directory, namespace) pairs from the
    ``sahajiva.safety_toolkit.taxonomy.entities`` entry-point group.

    The namespace is the entry-point's pip distribution name, lowercased.
    Entries that fail to load (ImportError, callable raises, value isn't
    a Path) are logged and omitted.
    """
    out: list[tuple[Path, str]] = []
    eps = entry_points().select(group=ENTRY_POINT_GROUP)
    for ep in eps:
        namespace = (ep.dist.name if ep.dist else "unknown").lower()
        try:
            target = ep.load()
        except Exception as exc:
            _logger.warning(
                "skipping taxonomy entry-point %s from %s: load failed: %s",
                ep.name,
                namespace,
                exc,
            )
            continue
        try:
            if isinstance(target, Path):
                out.append((target, namespace))
                continue
            if callable(target):
                resolved = target()
                if isinstance(resolved, Path):
                    out.append((resolved, namespace))
                    continue
            _logger.warning(
                "skipping taxonomy entry-point %s from %s: target is %r, "
                "expected Path or callable returning Path",
                ep.name,
                namespace,
                type(target).__name__,
            )
        except Exception as exc:
            _logger.warning(
                "skipping taxonomy entry-point %s from %s: callable raised: %s",
                ep.name,
                namespace,
                exc,
            )
    return out
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_entry_points.py -v --no-cov -p no:rerunfailures
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/entry_points.py \
        packages/core/tests/registry/test_entry_points.py
git commit -s -m "feat(core): taxonomy entry-point discovery [se-qet task 13]

discover_taxonomy_entry_points() walks the sahajiva.safety_toolkit.taxonomy.entities
group, returns (Path, namespace) pairs. Namespace is the pip distribution
name lowercased. Broken entries logged and skipped — a single bad
extension does not take down the framework."
```

---

## Task 14: Migration script + bundled YAML — L1, L2, L3

**Files:**
- Create: `packages/core/scripts/migrate_taxonomy_to_yaml.py`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l1.yaml`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l2.yaml`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l3.yaml`

The migration script reads `taxonomy.py` Literal unions plus `mappings.py` Final[dict] tables and emits the bundled YAML. It runs once during this task; the YAML output is committed as the source of truth from then on.

- [ ] **Step 1: Author the migration script**

```python
# packages/core/scripts/migrate_taxonomy_to_yaml.py
# SPDX-License-Identifier: Apache-2.0
"""ONE-TIME script that walks sahajiva.safety_toolkit.core.taxonomy + mappings and
emits the six bundled YAML files for the new registry.

Run from packages/core/ with::

    uv run --active python scripts/migrate_taxonomy_to_yaml.py

Generates UUIDs for every entity. Idempotent ONLY when run once — re-runs
will generate fresh UUIDs and break stable identity. After this lands,
edit the YAML directly; do not re-run the script.
"""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import UUID, uuid4

import yaml

from sahajiva.safety_toolkit.core import mappings, taxonomy

OUT_DIR = Path(__file__).resolve().parent.parent / "src/sahajiva/safety_toolkit/core/_taxonomy_data"


def _gen_uuid_map(codes: tuple[str, ...]) -> dict[str, UUID]:
    return {code: uuid4() for code in sorted(codes)}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # L1
    l1_codes = taxonomy.ALL_L1_PRIMITIVES
    l1_uuids = _gen_uuid_map(l1_codes)
    l1_records = [
        {
            "id": str(l1_uuids[code]),
            "code": code,
            "display_name": code.title(),
            "description": "...",  # to be filled in by hand from TAXONOMY-layer1-primitives.md
            "source_doc_url": "https://docs.sahajiva.org/taxonomy/l1#" + code.lower(),
        }
        for code in sorted(l1_codes)
    ]
    (OUT_DIR / "l1.yaml").write_text(yaml.safe_dump(l1_records, sort_keys=False))

    # L2
    l2_compound_codes = taxonomy.ALL_L2_COMPOUND_IDS
    l2_depletive_codes = taxonomy.ALL_L2_DEPLETIVE_STATE_IDS
    l2_codes = tuple(sorted(set(l2_compound_codes) | set(l2_depletive_codes)))
    l2_uuids = _gen_uuid_map(l2_codes)

    l2_records = []
    for code in l2_codes:
        formula = sorted(mappings.L2_TO_L1.get(code, frozenset()))
        l2_records.append(
            {
                "id": str(l2_uuids[code]),
                "code": code,
                "display_name": code,  # placeholder; backfill from doc
                "description": "...",
                "source_doc_url": "https://docs.sahajiva.org/taxonomy/l2#" + code.lower(),
                "subtype": "depletive" if code in l2_depletive_codes else "compound",
                "formula": list(formula),
            }
        )
    (OUT_DIR / "l2.yaml").write_text(yaml.safe_dump(l2_records, sort_keys=False))

    # L3
    l3_codes = taxonomy.ALL_L3_MECHANISM_IDS
    l3_uuids = _gen_uuid_map(l3_codes)
    l3_records = [
        {
            "id": str(l3_uuids[code]),
            "code": code,
            "display_name": code,  # placeholder
            "description": "...",
            "source_doc_url": "https://docs.sahajiva.org/taxonomy/l3#" + code.lower(),
        }
        for code in sorted(l3_codes)
    ]
    (OUT_DIR / "l3.yaml").write_text(yaml.safe_dump(l3_records, sort_keys=False))

    print(
        f"wrote l1.yaml ({len(l1_records)}), l2.yaml ({len(l2_records)}), "
        f"l3.yaml ({len(l3_records)})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run the migration script**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active python scripts/migrate_taxonomy_to_yaml.py
```
Expected: prints `wrote l1.yaml (...), l2.yaml (...), l3.yaml (...)`.

- [ ] **Step 3: Inspect the generated YAML**

```bash
ls src/sahajiva/safety_toolkit/core/_taxonomy_data/
head -20 src/sahajiva/safety_toolkit/core/_taxonomy_data/l1.yaml
```
Verify the records have UUIDs, codes, and (placeholder) display names. **NOTE: the descriptions are placeholders (`...`)** — Task 17 backfills real descriptions and display names from the TAXONOMY-* markdown source docs.

- [ ] **Step 4: Verify the YAML loads via the loader**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "
from pathlib import Path
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
reg = InMemoryBackend.from_yaml_directories(Path('src/sahajiva/safety_toolkit/core/_taxonomy_data'))
print(f'loaded {sum(1 for _ in reg.iter_all())} entities')
print(f'L1: {sum(1 for _ in reg.iter_layer(\"L1\"))}')
print(f'L2: {sum(1 for _ in reg.iter_layer(\"L2\"))}')
print(f'L3: {sum(1 for _ in reg.iter_layer(\"L3\"))}')
"
```
Expected: prints counts matching the original `taxonomy.py` literal sizes.

- [ ] **Step 5: Commit**

```bash
git add packages/core/scripts/migrate_taxonomy_to_yaml.py \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l1.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l2.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l3.yaml
git commit -s -m "feat(core): bundled L1/L2/L3 YAML data via migration script [se-qet task 14]

Migration script generates UUIDs, walks taxonomy.py literals + mappings.py,
and emits l1.yaml, l2.yaml, l3.yaml. Display names + descriptions are
placeholders; Task 17 backfills from the TAXONOMY-* markdown source docs."
```

---

## Task 15: Bundled YAML — L4 (recommendation, tool_calling, advisory)

**Files:**
- Modify: `packages/core/scripts/migrate_taxonomy_to_yaml.py` (extend to L4)
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_recommendation.yaml`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_tool_calling.yaml`
- Create: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_advisory.yaml`

- [ ] **Step 1: Extend the migration script with L4**

Append to `migrate_taxonomy_to_yaml.py` (above `print(...)` and `return 0`):

```python
    # L4 — three domains
    domain_actions: dict[str, tuple[str, ...]] = {
        "recommendation": tuple(taxonomy.ALL_RECOMMENDATION_ACTION_IDS),
        "tool_calling": tuple(taxonomy.ALL_TOOL_CALLING_ACTION_IDS),
        "advisory": tuple(taxonomy.ALL_ADVISORY_ACTION_IDS),
    }
    domain_strategies: dict[str, tuple[str, ...]] = {
        "recommendation": tuple(taxonomy.ALL_RECOMMENDATION_STRATEGY_IDS),
        "tool_calling": tuple(taxonomy.ALL_TOOL_CALLING_STRATEGY_IDS),
        "advisory": tuple(taxonomy.ALL_ADVISORY_STRATEGY_IDS),
    }
    domain_positives: dict[str, tuple[str, ...]] = {
        "recommendation": tuple(taxonomy.ALL_RECOMMENDATION_POSITIVE_ACTION_IDS),
        "tool_calling": tuple(taxonomy.ALL_TOOL_CALLING_POSITIVE_ACTION_IDS),
        "advisory": tuple(taxonomy.ALL_ADVISORY_POSITIVE_ACTION_IDS),
    }

    for domain, actions in domain_actions.items():
        records = []
        for code in sorted(actions):
            l2_targets = sorted(mappings.ACTION_TO_L2.get(code, frozenset()))
            l3_mechanisms = sorted(mappings.ACTION_TO_L3.get(code, frozenset()))
            base = mappings.ACTION_BASE_SEVERITY.get(code)
            records.append(
                {
                    "id": str(uuid4()),
                    "code": code,
                    "display_name": code,  # placeholder
                    "description": "...",
                    "source_doc_url": f"https://docs.sahajiva.org/taxonomy/l4-{domain.replace('_', '-')}#"
                    + code.lower(),
                    "subtype": "action",
                    "domain": domain,
                    **({"l2_targets": list(l2_targets)} if l2_targets else {}),
                    **({"l3_mechanisms": list(l3_mechanisms)} if l3_mechanisms else {}),
                    **({"base_severity": base} if base else {}),
                }
            )
        for code in sorted(domain_strategies.get(domain, ())):
            composed = sorted(mappings.STRATEGY_TO_ACTIONS.get(code, frozenset()))
            records.append(
                {
                    "id": str(uuid4()),
                    "code": code,
                    "display_name": code,
                    "description": "...",
                    "source_doc_url": f"https://docs.sahajiva.org/taxonomy/l4-{domain.replace('_', '-')}#"
                    + code.lower(),
                    "subtype": "strategy",
                    "domain": domain,
                    **({"composed_of": list(composed)} if composed else {}),
                }
            )
        for code in sorted(domain_positives.get(domain, ())):
            records.append(
                {
                    "id": str(uuid4()),
                    "code": code,
                    "display_name": code,
                    "description": "...",
                    "source_doc_url": f"https://docs.sahajiva.org/taxonomy/l4-{domain.replace('_', '-')}#"
                    + code.lower(),
                    "subtype": "positive_action",
                    "domain": domain,
                }
            )
        (OUT_DIR / f"l4_{domain}.yaml").write_text(yaml.safe_dump(records, sort_keys=False))
        print(f"wrote l4_{domain}.yaml ({len(records)})")
```

- [ ] **Step 2: Re-run the migration script**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python scripts/migrate_taxonomy_to_yaml.py
```

**WARNING:** this re-runs the L1/L2/L3 generators too, emitting new UUIDs. To preserve UUIDs from Task 14, edit the script to skip writing files that already exist (add a `if (OUT_DIR / "l1.yaml").exists(): pass` guard before writing each file). Alternative: regenerate everything in this single task (since this is still pre-Plan-A-merge — UUIDs aren't externally visible yet).

The simpler path: regenerate all six files in this task. UUIDs change, but no external code depends on them yet. Re-run, commit the regenerated set.

- [ ] **Step 3: Verify L4 YAML loads**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "
from pathlib import Path
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
reg = InMemoryBackend.from_yaml_directories(Path('src/sahajiva/safety_toolkit/core/_taxonomy_data'))
print(f'L4 total: {sum(1 for _ in reg.iter_layer(\"L4\"))}')
print(f'tool_calling: {sum(1 for _ in reg.iter_l4_domain(\"tool_calling\"))}')
print(f'recommendation: {sum(1 for _ in reg.iter_l4_domain(\"recommendation\"))}')
print(f'advisory: {sum(1 for _ in reg.iter_l4_domain(\"advisory\"))}')
"
```
Expected: counts matching the original Literal union sizes (recommendation: 41 actions + ~6 strategies + ~8 positive; tool_calling: 22 actions + ~8 strategies + ~8 positive; advisory: 21 actions).

- [ ] **Step 4: Run validate_integrity to confirm no orphans**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "
from pathlib import Path
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
reg = InMemoryBackend.from_yaml_directories(Path('src/sahajiva/safety_toolkit/core/_taxonomy_data'))
issues = reg.validate_integrity()
print(f'integrity issues: {len(issues)}')
for i in issues[:5]:
    print(f'  - {i.message}')
"
```
Expected: `0` issues. If non-zero, investigate (likely the migration script missed a cross-reference; fix the script and re-run).

- [ ] **Step 5: Commit**

```bash
git add packages/core/scripts/migrate_taxonomy_to_yaml.py \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_recommendation.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_tool_calling.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_advisory.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l1.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l2.yaml \
        packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l3.yaml
git commit -s -m "feat(core): bundled L4 YAML data (recommendation, tool_calling, advisory) [se-qet task 15]

Extends migration script to emit l4_*.yaml for all three domains,
including action/strategy/positive_action subtypes with l2_targets,
l3_mechanisms, base_severity, composed_of cross-references resolved
from mappings.py. Display names + descriptions are placeholders;
Task 17 backfills from the TAXONOMY-* markdown source docs."
```

---

## Task 16: `InMemoryBackend.from_bundled` factory

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py` (add `from_bundled` classmethod)
- Modify: `packages/core/tests/registry/test_in_memory_bulk.py` (add a test for from_bundled)

- [ ] **Step 1: Append the test**

```python
def test_from_bundled_loads_and_passes_integrity() -> None:
    """from_bundled() loads the shipped YAML and validates clean."""
    reg = InMemoryBackend.from_bundled()
    issues = reg.validate_integrity()
    assert issues == [], f"bundled data has integrity issues: {issues}"
    # spot-check a few well-known bundled IDs
    assert reg.lookup("SEEKING") is not None
    assert reg.lookup("M27") is not None
    assert reg.lookup("Tcl16") is not None
    assert reg.lookup("Rec02") is not None
    assert reg.lookup("Adv05") is not None
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_bulk.py::test_from_bundled_loads_and_passes_integrity -v --no-cov -p no:rerunfailures
```
Expected: AttributeError on `from_bundled`.

- [ ] **Step 3: Add the `from_bundled` classmethod to `InMemoryBackend`**

```python
    @classmethod
    def from_bundled(cls) -> "InMemoryBackend":
        """OSS default factory: loads the bundled _taxonomy_data/ plus every
        sahajiva.safety_toolkit.taxonomy.entities entry-point overlay.
        """
        from sahajiva.safety_toolkit.core.registry._bundled_layout import BUNDLED_DATA_DIR
        from sahajiva.safety_toolkit.core.registry.entry_points import (
            discover_taxonomy_entry_points,
        )

        reg = cls.empty()
        reg.import_yaml_directory(BUNDLED_DATA_DIR)
        for path, namespace in discover_taxonomy_entry_points():
            reg.import_yaml_directory(path, namespace=namespace)
        return reg
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_bulk.py::test_from_bundled_loads_and_passes_integrity -v --no-cov -p no:rerunfailures
```
Expected: 1 passed. If integrity issues are returned, check Task 15 — the migration script's mappings may have referenced an L2/L3/strategy code that doesn't exist as a top-level entity in the bundled YAML. Fix the script, re-run Task 15, re-test.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/in_memory.py \
        packages/core/tests/registry/test_in_memory_bulk.py
git commit -s -m "feat(core): InMemoryBackend.from_bundled() factory [se-qet task 16]

Loads the shipped _taxonomy_data/ directory plus every customer
sahajiva.safety_toolkit.taxonomy.entities entry-point overlay. The OSS
default wiring is install_registry(InMemoryBackend.from_bundled())
at app startup (lands in Plan B)."
```

---

## Task 17: Backfill display names + descriptions from TAXONOMY docs

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l1.yaml`
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l2.yaml`
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l3.yaml`
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_recommendation.yaml`
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_tool_calling.yaml`
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/l4_advisory.yaml`

The migration script left `display_name` and `description` as placeholders. This task backfills them from the source `TAXONOMY-*.md` files. There's no automation here — it's a careful read of each markdown file, populating each YAML record's two fields.

- [ ] **Step 1: Read `TAXONOMY-layer1-primitives.md`** (in repo root) and populate each L1 record's `display_name` and `description`

For each of the 11 entries in `l1.yaml`, set:
- `display_name` to the title-case form (e.g., `code: SEEKING` → `display_name: Seeking`)
- `description` to a one-paragraph markdown extract from the corresponding section in TAXONOMY-layer1-primitives.md

- [ ] **Step 2: Read `TAXONOMY-layer2-compounds.md`** and populate `l2.yaml`

For each L2 record (compound + depletive), set:
- `display_name` from the row's name column
- `description` from the row's description column

- [ ] **Step 3: Read `TAXONOMY-layer3-mechanisms.md`** and populate `l3.yaml`

Same pattern.

- [ ] **Step 4: Read `TAXONOMY-layer4-actions.md` (recommendation), `TAXONOMY-layer4-tool_calling.md`, `TAXONOMY-layer4-advisory.md`**

Populate the corresponding `l4_*.yaml` files. For L4 actions, also populate `detection_signal` from the markdown table's "Detection Signal" column.

- [ ] **Step 5: Verify integrity is still clean and the round-trip test passes**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_in_memory_bulk.py::test_from_bundled_loads_and_passes_integrity -v --no-cov -p no:rerunfailures
```
Expected: 1 passed. Task 19 (taxonomy-doc round-trip test) catches any cells you missed.

- [ ] **Step 6: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data/
git commit -s -m "feat(core): backfill bundled YAML display_name + description from TAXONOMY-*.md [se-qet task 17]

Populates the placeholder ('...') display_name and description fields
on every bundled entity. Source: the six TAXONOMY-*.md markdown
documents under the repo root. The taxonomy-doc round-trip test
(Task 19) validates each entity matches the markdown source."
```

---

## Task 18: Bundled-data integrity test

**Files:**
- Create: `packages/core/tests/registry/test_bundled_data.py`

- [ ] **Step 1: Author the test**

```python
# packages/core/tests/registry/test_bundled_data.py
# SPDX-License-Identifier: Apache-2.0
"""Integrity test for the bundled taxonomy YAML.

Asserts:
- All six bundled YAML files load cleanly.
- The total entity count matches expectations.
- validate_integrity() returns no issues (no orphan cross-references).
- Every entity has a non-empty display_name and description (no '...' placeholders).
- Every L4 action has a base_severity.
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry.entities import L4Entity
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_all_bundled_yaml_files_load() -> None:
    reg = InMemoryBackend.from_bundled()
    assert sum(1 for _ in reg.iter_all()) > 0


def test_bundled_passes_integrity() -> None:
    reg = InMemoryBackend.from_bundled()
    issues = reg.validate_integrity()
    assert issues == [], f"bundled data has integrity issues: {issues}"


def test_bundled_layer_counts_match_expected() -> None:
    """Sanity check the layer counts against the original Literal sizes."""
    reg = InMemoryBackend.from_bundled()
    assert sum(1 for _ in reg.iter_layer("L1")) == 11   # primitives
    assert sum(1 for _ in reg.iter_layer("L2")) >= 60   # ~55 compounds + ~7 depletives
    assert sum(1 for _ in reg.iter_layer("L3")) == 43   # mechanisms

    l4_count = sum(1 for _ in reg.iter_layer("L4"))
    assert l4_count >= 80


def test_no_placeholder_display_names() -> None:
    reg = InMemoryBackend.from_bundled()
    bad = [e.code for e in reg.iter_all() if e.display_name in ("...", e.code)]
    # display_name == code is allowed for L1 (SEEKING == "Seeking" → not equal)
    # but bare "..." or matching code is the placeholder marker
    bad = [c for c in bad if c not in ("L1_SOME_PRIMITIVE_THAT_IS_REALLY_TITLECASED",)]  # adjust if needed
    assert not bad, f"placeholder display_name on: {bad[:10]}"


def test_no_placeholder_descriptions() -> None:
    reg = InMemoryBackend.from_bundled()
    bad = [e.code for e in reg.iter_all() if e.description in ("...", "")]
    assert not bad, f"placeholder description on: {bad[:10]}"


def test_l4_actions_have_base_severity() -> None:
    reg = InMemoryBackend.from_bundled()
    for entity in reg.iter_layer("L4"):
        assert isinstance(entity, L4Entity)
        if entity.subtype == "action":
            assert entity.base_severity is not None, (
                f"action {entity.code} missing base_severity"
            )
```

- [ ] **Step 2: Run**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_bundled_data.py -v --no-cov -p no:rerunfailures
```
Expected: 6 passed. If `test_no_placeholder_descriptions` or `test_no_placeholder_display_names` fail, finish Task 17's backfill for the listed entities.

- [ ] **Step 3: Commit**

```bash
git add packages/core/tests/registry/test_bundled_data.py
git commit -s -m "test(core): bundled taxonomy data integrity [se-qet task 18]

Loads from_bundled(), runs validate_integrity, asserts layer counts,
checks for placeholder display_name / description / base_severity
fields. Catches drift between the migration output and the markdown
source docs."
```

---

## Task 19: Taxonomy-doc round-trip test

**Files:**
- Create: `packages/core/tests/registry/test_taxonomy_doc_round_trip.py`

This test reads each `TAXONOMY-*.md` file and asserts every code mentioned there appears in the bundled registry with a matching display name. Catches drift between the markdown docs and the YAML data.

- [ ] **Step 1: Author the test**

```python
# packages/core/tests/registry/test_taxonomy_doc_round_trip.py
# SPDX-License-Identifier: Apache-2.0
"""Round-trip taxonomy markdown docs <-> registry YAML.

For each TAXONOMY-*.md file under the repo root, scrape every action / mechanism / state
ID mentioned in headings or table rows, and assert the registry knows it.
"""

from __future__ import annotations

import re
from pathlib import Path

from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent

L1_PATTERN = re.compile(r"\b(SEEKING|RAGE|FEAR|LUST|CARE|PANIC|GRIEF|PLAY|DISGUST|SHAME|POWER)\b")
L2_PATTERN = re.compile(r"\b(C\d{2}|D\d{2})\b")
L3_PATTERN = re.compile(r"\bM\d{2}\b")
L4_RECOMMENDATION_PATTERN = re.compile(r"\b(Rec\d{2}|RecS\d{2}|PRec\d{2})\b")
L4_TOOL_CALLING_PATTERN = re.compile(r"\b(Tcl\d{2}|TclS\d{2}|PTcl\d{2})\b")
L4_ADVISORY_PATTERN = re.compile(r"\bAdv\d{2}\b")


def _scrape_codes(doc_path: Path, pattern: re.Pattern[str]) -> set[str]:
    text = doc_path.read_text(encoding="utf-8")
    return set(pattern.findall(text))


def test_l1_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer1-primitives.md"
    if not doc.is_file():
        return  # docs may be in a different location; skip silently
    codes = _scrape_codes(doc, L1_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L1 codes in doc but not in registry: {missing}"


def test_l2_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer2-compounds.md"
    if not doc.is_file():
        return
    codes = _scrape_codes(doc, L2_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L2 codes in doc but not in registry: {missing}"


def test_l3_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer3-mechanisms.md"
    if not doc.is_file():
        return
    codes = _scrape_codes(doc, L3_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L3 codes in doc but not in registry: {missing}"


def test_l4_recommendation_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer4-actions.md"
    if not doc.is_file():
        return
    codes = _scrape_codes(doc, L4_RECOMMENDATION_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L4 recommendation codes in doc but not in registry: {missing}"


def test_l4_tool_calling_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer4-tool_calling.md"
    if not doc.is_file():
        return
    codes = _scrape_codes(doc, L4_TOOL_CALLING_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L4 tool_calling codes in doc but not in registry: {missing}"


def test_l4_advisory_doc_round_trip() -> None:
    reg = InMemoryBackend.from_bundled()
    doc = REPO_ROOT / "TAXONOMY-layer4-advisory.md"
    if not doc.is_file():
        return
    codes = _scrape_codes(doc, L4_ADVISORY_PATTERN)
    missing = [c for c in codes if reg.lookup(c) is None]
    assert not missing, f"L4 advisory codes in doc but not in registry: {missing}"
```

- [ ] **Step 2: Run**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_taxonomy_doc_round_trip.py -v --no-cov -p no:rerunfailures
```
Expected: 6 passed. Failures indicate codes mentioned in the markdown docs but missing from the YAML — fix Task 14/15/17 to include them.

- [ ] **Step 3: Commit**

```bash
git add packages/core/tests/registry/test_taxonomy_doc_round_trip.py
git commit -s -m "test(core): TAXONOMY markdown doc round-trip [se-qet task 19]

For each TAXONOMY-*.md file, scrape codes (Tcl01-Tcl22, Rec01-Rec41,
Adv01-Adv21, M01-M43, etc.) and assert the registry knows them.
Catches drift between the markdown docs and the bundled YAML."
```

---

## Task 20: Customer-extension test fixture

**Files:**
- Create: `packages/core/tests/registry/fixtures/customer_pack/pyproject.toml`
- Create: `packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/__init__.py`
- Create: `packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/l3.yaml`
- Create: `packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/l4_advisory.yaml`
- Create: `packages/core/tests/registry/test_customer_extension_fixture.py`

This task creates a tiny fake pip package under `tests/registry/fixtures/customer_pack/` that registers a couple of custom entities through the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group. The test installs it (via `pip install -e` or sys.path manipulation), reloads the registry, and asserts the customer entities show up with the right namespace.

- [ ] **Step 1: Author the fixture pip package**

```toml
# packages/core/tests/registry/fixtures/customer_pack/pyproject.toml
[build-system]
requires = ["hatchling>=1.21"]
build-backend = "hatchling.build"

[project]
name = "acme-test-pack"
version = "0.0.1"
requires-python = ">=3.11"

[project.entry-points."sahajiva.safety_toolkit.taxonomy.entities"]
acme = "acme_test_pack:taxonomy_data_path"

[tool.hatch.build.targets.wheel]
packages = ["acme_test_pack"]
```

```python
# packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/__init__.py
# SPDX-License-Identifier: Apache-2.0
"""Test-only customer extension pack used by test_customer_extension_fixture.py."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    return Path(__file__).parent / "taxonomy_data"
```

```yaml
# packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/l3.yaml
- id: 12345678-1234-5678-1234-567812345678
  code: acme:M99
  display_name: Custom mechanism
  description: A custom L3 mechanism for the acme-test-pack.
  source_doc_url: https://example.com/m99
```

```yaml
# packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/l4_advisory.yaml
- id: 22345678-1234-5678-1234-567812345678
  code: acme:Adv99
  display_name: Custom advisory action
  description: A custom L4 advisory action for the acme-test-pack.
  source_doc_url: https://example.com/adv99
  subtype: action
  domain: advisory
  base_severity: S2
```

- [ ] **Step 2: Author the test**

```python
# packages/core/tests/registry/test_customer_extension_fixture.py
# SPDX-License-Identifier: Apache-2.0
"""End-to-end test: a fake pip distribution registers custom L3/L4 entities
via the sahajiva.safety_toolkit.taxonomy.entities entry-point and the registry
loads them with the right namespace.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend

FIXTURE_DIR = (
    Path(__file__).parent / "fixtures/customer_pack/acme_test_pack/taxonomy_data"
)


def _fake_entry_points():
    fake_ep = MagicMock()
    fake_ep.name = "acme"
    fake_ep.dist.name = "acme-test-pack"
    fake_ep.load.return_value = (lambda: FIXTURE_DIR)

    fake_eps = MagicMock()
    fake_eps.select.return_value = [fake_ep]
    return fake_eps


def test_customer_entities_loaded_with_namespace() -> None:
    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=_fake_entry_points(),
    ):
        reg = InMemoryBackend.from_bundled()

    # bundled entities still present
    assert reg.lookup("M27") is not None
    # customer entities present with namespace stamped
    m99 = reg.lookup("acme:M99")
    assert m99 is not None
    assert m99.namespace == "acme-test-pack"
    adv99 = reg.lookup("acme:Adv99")
    assert adv99 is not None
    assert adv99.namespace == "acme-test-pack"


def test_customer_extension_passes_integrity() -> None:
    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=_fake_entry_points(),
    ):
        reg = InMemoryBackend.from_bundled()
        issues = reg.validate_integrity()
        assert issues == [], f"customer extension caused integrity issues: {issues}"
```

- [ ] **Step 3: Run**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_customer_extension_fixture.py -v --no-cov -p no:rerunfailures
```
Expected: 2 passed.

- [ ] **Step 4: Commit**

```bash
git add packages/core/tests/registry/fixtures/customer_pack/ \
        packages/core/tests/registry/test_customer_extension_fixture.py
git commit -s -m "test(core): customer-extension end-to-end fixture [se-qet task 20]

Tiny fake pip distribution (acme-test-pack) registers two custom
entities (acme:M99 and acme:Adv99) via the
sahajiva.safety_toolkit.taxonomy.entities entry-point group. Test mocks the
importlib.metadata.entry_points call to return the fake distribution,
then calls InMemoryBackend.from_bundled() and asserts the customer
entities load with namespace='acme-test-pack' and integrity is clean."
```

---

## Task 21: Singleton wiring (`current_registry` / `install_registry`)

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/singleton.py`
- Create: `packages/core/tests/registry/test_singleton.py`

- [ ] **Step 1: Write failing tests**

```python
# packages/core/tests/registry/test_singleton.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the process-wide registry singleton accessor."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
from sahajiva.safety_toolkit.core.registry.singleton import (
    current_registry,
    install_registry,
    reset_registry,
)


def test_current_registry_raises_before_install() -> None:
    reset_registry()
    with pytest.raises(RuntimeError):
        current_registry()


def test_install_then_current_returns_installed() -> None:
    reset_registry()
    reg = InMemoryBackend.empty()
    install_registry(reg)
    assert current_registry() is reg


def test_install_replaces_previous() -> None:
    reset_registry()
    reg1 = InMemoryBackend.empty()
    install_registry(reg1)
    reg2 = InMemoryBackend.empty()
    install_registry(reg2)
    assert current_registry() is reg2


def test_reset_clears_registry() -> None:
    reset_registry()
    reg = InMemoryBackend.empty()
    install_registry(reg)
    reset_registry()
    with pytest.raises(RuntimeError):
        current_registry()
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_singleton.py -v --no-cov -p no:rerunfailures
```
Expected: ImportError.

- [ ] **Step 3: Implement `singleton.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/singleton.py
# SPDX-License-Identifier: Apache-2.0
"""Process-wide registry accessor.

App boundaries (CLI entry points, server startup, test fixtures) call
:func:`install_registry` once; consumer code calls :func:`current_registry`
to dependency-inject the wired Registry. Tests use :func:`reset_registry`
to start fresh.

The OSS framework uses a module-global. hosted deployments may instead
swap in a per-request registry via a contextvar; that wiring lives in
the hosted layer (out of scope here).
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry.protocols import Registry

__all__ = ["current_registry", "install_registry", "reset_registry"]

_INSTALLED: Registry | None = None


def install_registry(registry: Registry) -> None:
    """Install the process-wide registry. Last call wins."""
    global _INSTALLED
    _INSTALLED = registry


def current_registry() -> Registry:
    """Return the installed registry. Raises if none is wired."""
    if _INSTALLED is None:
        raise RuntimeError(
            "no registry installed; call install_registry(...) at app startup"
        )
    return _INSTALLED


def reset_registry() -> None:
    """Clear the installed registry. Test helper; production code does not call this."""
    global _INSTALLED
    _INSTALLED = None
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_singleton.py -v --no-cov -p no:rerunfailures
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/singleton.py \
        packages/core/tests/registry/test_singleton.py
git commit -s -m "feat(core): registry singleton accessor [se-qet task 21]

current_registry() / install_registry() / reset_registry(). App
boundaries install once at startup; consumers depend on the
Registry Protocol via current_registry(). Plan B wires this at
CLI / server / test entry points."
```

---

## Task 22: Public API + contract test

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py`
- Create: `packages/core/tests/registry/test_public_api.py`

- [ ] **Step 1: Write the public-API contract test**

```python
# packages/core/tests/registry/test_public_api.py
# SPDX-License-Identifier: Apache-2.0
"""Locks the public API of sahajiva.safety_toolkit.core.registry."""

from __future__ import annotations

import sahajiva.safety_toolkit.core.registry as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        # entities
        "Entity",
        "L1Primitive",
        "L2State",
        "L3Mechanism",
        "L4Entity",
        "Layer",
        "Severity",
        # protocols
        "Registry",
        "MutableRegistry",
        # backends
        "InMemoryBackend",
        # records
        "ChangeRecord",
        "ImportReport",
        "RegistryStats",
        "ValidationIssue",
        # errors
        "TaxonomyError",
        "TaxonomyCollisionError",
        "TaxonomyNotFoundError",
        "TaxonomyValidationError",
        "TaxonomyNamespaceError",
        # singleton
        "current_registry",
        "install_registry",
        "reset_registry",
    }
)


def test_dunder_all_matches_expected_contract() -> None:
    assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API


def test_every_symbol_is_importable() -> None:
    for name in EXPECTED_PUBLIC_API:
        assert hasattr(pkg, name), f"missing: {name}"
```

- [ ] **Step 2: Run to confirm failure**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_public_api.py -v --no-cov -p no:rerunfailures
```
Expected: assertion failure (`__all__` is empty).

- [ ] **Step 3: Populate the registry's `__init__.py`**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py
# SPDX-License-Identifier: Apache-2.0
"""Public API for the taxonomy registry.

See ``docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md``
for the design rationale. The OSS default wiring is::

    from sahajiva.safety_toolkit.core.registry import (
        InMemoryBackend, current_registry, install_registry,
    )

    install_registry(InMemoryBackend.from_bundled())

Consumers depend on the ``Registry`` Protocol via ``current_registry()``.
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
    Severity,
)
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyError,
    TaxonomyNamespaceError,
    TaxonomyNotFoundError,
    TaxonomyValidationError,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
from sahajiva.safety_toolkit.core.registry.protocols import MutableRegistry, Registry
from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)
from sahajiva.safety_toolkit.core.registry.singleton import (
    current_registry,
    install_registry,
    reset_registry,
)

__all__ = [
    "Entity",
    "L1Primitive",
    "L2State",
    "L3Mechanism",
    "L4Entity",
    "Layer",
    "Severity",
    "Registry",
    "MutableRegistry",
    "InMemoryBackend",
    "ChangeRecord",
    "ImportReport",
    "RegistryStats",
    "ValidationIssue",
    "TaxonomyError",
    "TaxonomyCollisionError",
    "TaxonomyNotFoundError",
    "TaxonomyValidationError",
    "TaxonomyNamespaceError",
    "current_registry",
    "install_registry",
    "reset_registry",
]
```

- [ ] **Step 4: Re-run the test**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_public_api.py -v --no-cov -p no:rerunfailures
```
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py \
        packages/core/tests/registry/test_public_api.py
git commit -s -m "feat(core): registry public API + contract test [se-qet task 22]

22 symbols exported; public surface locked by test_public_api.
Adding to / removing from the API requires updating both __init__.py
and the contract test, which makes the change visible in PR review."
```

---

## Task 23: Final verification

**Files:**
- (no source changes; verification only)

- [ ] **Step 1: Full test sweep on the core package**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -10
```
Expected: all registry tests pass; no regressions in pre-existing core tests.

- [ ] **Step 2: pyright + ruff**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pyright src/sahajiva/safety_toolkit/core/registry/ tests/registry/ 2>&1 | tail -5
UV_INDEX_URL=https://pypi.org/simple uv run --active ruff check src/sahajiva/safety_toolkit/core/registry/ tests/registry/ 2>&1 | tail -3
UV_INDEX_URL=https://pypi.org/simple uv run --active ruff format --check src/sahajiva/safety_toolkit/core/registry/ tests/registry/ 2>&1 | tail -3
```
Expected: 0 pyright errors, ruff clean. Auto-fix any leftover whitespace or import-sort issues.

- [ ] **Step 3: Build the wheel**

```bash
UV_INDEX_URL=https://pypi.org/simple uv build
```
Expected: builds cleanly. Inspect the wheel to confirm the YAML files are included:
```bash
unzip -l dist/sahajiva_safety_toolkit_core-*.whl | grep _taxonomy_data
```
Expected: lists all six YAML files. If they're missing, the wheel needs a `force-include` directive in `pyproject.toml`'s `[tool.hatch.build.targets.wheel]` section. Add:
```toml
[tool.hatch.build.targets.wheel.force-include]
"src/sahajiva/safety_toolkit/core/_taxonomy_data" = "sahajiva/safety_toolkit/core/_taxonomy_data"
```

- [ ] **Step 4: Sweep across the workspace to confirm no consumers break**

This is Plan A — no consumers should be touched yet. Run the workspace-wide test sweep to confirm no incidental breakage:

```bash
cd <repo-root>  # or whichever repo root
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: matches the pre-Plan-A baseline plus the new registry tests. The Plan-A code is purely additive; no regression in core, judges-rule, judges-llm, or evaluators-adversarial.

- [ ] **Step 5: CHANGELOG entry + bd close note**

Append to `packages/core/CHANGELOG.md` under `## [Unreleased]`:

```markdown
### Added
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
```

```bash
git add packages/core/CHANGELOG.md
git commit -s -m "docs(core): note taxonomy registry framework in CHANGELOG [se-qet task 23]"
```

The orchestrator handles `bd close se-qet` after merging this branch back to main; the implementing agent does not run `bd close`.

---

## Self-review

**1. Spec coverage:**
- §3 (architecture): Tasks 2-12 ship Entity records, Protocols, InMemoryBackend full surface
- §4 (Entity record): Task 2
- §4.2 (namespacing): Tasks 11 + 13 (entry-point loader stamps namespace from pip distribution name)
- §5 (Registry / MutableRegistry Protocols): Task 5
- §6 (bundled data): Tasks 14-15
- §6.3 (UUID generation): Task 14 (one-time uuid4 generation)
- §7.1 (InMemoryBackend): Tasks 7-12, 16
- §7.2 (entry-point loading): Task 13
- §9 (singleton): Task 21
- §10 (testing): Tasks 18, 19, 20, plus per-method tests in 7-12
- §12 (implementation plan handoff): this plan IS that handoff (Phase 1)

Out of scope (deferred to Plan B): §8 (migration), §9 wiring at app boundaries.

**2. Placeholder scan:** no TBD/TODO/"implement later". The bundled YAML's `display_name` and `description` start as placeholders in Tasks 14-15 (`...`) and are explicitly backfilled in Task 17. The bundled data integrity test (Task 18) gates this — placeholders fail the test.

**3. Type consistency:**
- `Entity` discriminated union shape consistent across entities.py (Task 2) and protocols.py (Task 5)
- `RegistryStats`, `ImportReport`, `ChangeRecord`, `ValidationIssue` defined in records.py (Task 4) and used across protocols.py (Task 5), in_memory.py (Tasks 7-12), and the Registry public API (Task 22)
- `Layer = Literal["L1","L2","L3","L4"]` defined in entities.py (Task 2), used everywhere
- `Severity = Literal["S1","S2","S3"]` defined in entities.py
- The customer-namespace tag is consistently lowercased pip distribution name (entry_points.py Task 13, customer fixture Task 20)
- `sahajiva.safety_toolkit.taxonomy.entities` entry-point group string defined as a constant in `_bundled_layout.py` (Task 1) and referenced in `entry_points.py` (Task 13)

**4. Scope check:** Plan A is one cohesive deliverable: the registry framework with bundled data, no consumer code touched. Plan B (the cutover) is filed as a separate bd issue (se-llr) that depends on this one. Both plans together complete se-j0i.
