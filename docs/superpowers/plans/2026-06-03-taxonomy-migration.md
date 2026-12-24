# Taxonomy Migration + Cross-Package Wiring Implementation Plan (Phase 2 of se-j0i)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut consumer code over to the registry shipped in Plan A (`se-qet`). Relax `Detection.action_id` and other taxonomy-typed Pydantic fields from closed `Literal[...]` unions to `str` validated by `current_registry().lookup_or_raise(code)`. Delete `packages/core/src/sahajiva/safety_toolkit/core/mappings.py` (replaced by registry queries). Update `sahajiva-safety-toolkit-judges-llm` `Manifest.action_id` validators. Update `sahajiva-safety-toolkit-judges-rule` consumers that import the old `Literal` aliases. Wire `install_registry(InMemoryBackend.from_bundled())` at CLI / server / test entry points. Update the CLAUDE.md "L1-L3 stable across products" invariant text. Deprecate the old `taxonomy.py` `Literal` aliases for one minor version (keep with deprecation warnings, then remove in a follow-up).

**Architecture:** Per `docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md` §8 (migration). The registry from Plan A becomes the single source of truth at runtime; the old `taxonomy.py` module survives as a deprecation shim that re-exports a small set of legacy symbols and emits warnings. `mappings.py` is deleted outright (no shim — its consumers migrate to registry queries directly). All app entry points wire `install_registry(InMemoryBackend.from_bundled())` once at startup.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest, ruff, pyright strict, uv workspace. Cross-package: `sahajiva-safety-toolkit-core`, `sahajiva-safety-toolkit-judges-rule`, `sahajiva-safety-toolkit-judges-llm`, `sahajiva-safety-toolkit-evaluators-adversarial`, `sahajiva-safety-toolkit-examples`.

**bd issue:** `se-llr` (parent: `se-j0i`).

**Prerequisites:**
- Plan A (`se-qet`) merged to main. Verify with: `grep -rn "InMemoryBackend.from_bundled" packages/core/src/`. Should return at least one match.

**Out of scope:**
- Removing the old `taxonomy.py` Literal unions outright (kept as deprecation shim for one minor version)
- Adding a `PostgresBackend` or `HttpBackend`
- Adding a UI
- Wiring rule judges to read `base_severity` from the registry. Concrete `RuleJudge` subclasses currently hardcode the per-rule severity literal in `judges-rule/.../{recommendation,tool_calling,advisory}.py`; they don't read from `mappings.py` (which never had an `ACTION_BASE_SEVERITY` dict). When that wiring lands later, the consumer must handle `entity.base_severity: Severity | SeverityExpr | None` — typically by unwrapping `SeverityExpr.floor` and mapping `escalations[when=structural]` onto the existing `_apply_severity_escalation(structural_floor=...)` parameter. Tracked separately; not in this plan.

---

## File structure

This plan modifies files across multiple packages. New files are minimal:

```
packages/
├── core/
│   ├── src/sahajiva/safety_toolkit/core/
│   │   ├── taxonomy.py                          # DEPRECATED — kept as shim with DeprecationWarning
│   │   ├── mappings.py                          # DELETED
│   │   ├── scorecard.py                         # MODIFIED — Detection fields use per-layer code subtypes
│   │   └── registry/                            # (created in Plan A; Task 2 adds per-layer code classes)
│   ├── tests/
│   │   ├── test_taxonomy_deprecation.py         # NEW — warns on import of legacy unions
│   │   └── test_scorecard_action_id_validation.py    # NEW — registry-backed validation
│   └── conftest.py                              # NEW — installs registry in pytest fixture
├── judges-rule/
│   ├── src/sahajiva/safety_toolkit/judges/rule/
│   │   └── (multiple files)                     # MODIFIED — replace `from ...taxonomy import ActionId` etc.
│   └── tests/
│       └── conftest.py                          # NEW — installs registry in pytest fixture
├── judges-llm/
│   ├── src/sahajiva/safety_toolkit/judges/llm/
│   │   └── manifest.py                          # MODIFIED — Manifest.action_id field validator
│   └── tests/
│       └── conftest.py                          # NEW — installs registry in pytest fixture
├── evaluators-adversarial/
│   ├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   │   └── cli.py                               # MODIFIED — install_registry at CLI entry point
│   └── tests/
│       └── conftest.py                          # NEW — installs registry in pytest fixture
└── examples/
    ├── tool-calling/run.py                     # MODIFIED — install_registry at script entry point
    ├── recommendation/run.py                          # MODIFIED — install_registry at script entry point
    └── conftest.py                              # NEW — installs registry in pytest fixture

CLAUDE.md                                         # MODIFIED — invariant text
```

---

## Conventions

Same as Plan A: SPDX header on every new Python file, Pydantic v2, `UV_INDEX_URL=https://pypi.org/simple` on uv invocations, `-p no:rerunfailures` on pytest, `git commit -s` for DCO. GPG signing is disabled per the worktree configuration; use `git config --local gpg.sign false` if commits fail on signing.

The pattern for installing the registry in tests is a session-scoped autouse fixture in each package's `conftest.py`:

```python
# tests/conftest.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry() -> None:
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
```

---

## Task 1: Sanity-check that Plan A landed

**Files:** none (verification step)

- [ ] **Step 1: Verify the registry symbols are importable**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "
from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend, current_registry, install_registry,
    Registry, MutableRegistry, Entity,
)
print('OK')
"
```
Expected: prints `OK`.

- [ ] **Step 2: Verify bundled data loads cleanly**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python -c "
from sahajiva.safety_toolkit.core.registry import InMemoryBackend
reg = InMemoryBackend.from_bundled()
issues = reg.validate_integrity()
assert issues == [], issues
print(f'OK: {sum(1 for _ in reg.iter_all())} entities loaded')
"
```
Expected: prints `OK: <count> entities loaded`. If this fails, stop — Plan A's bundled-data tasks (14, 15, 17) need re-running before continuing.

- [ ] **Step 3: Capture the baseline test count for later regression checks**

```bash
cd <repo-root>  # or whichever repo root
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -3
```
Record the pass count. The full sweep at the end of this plan must match (modulo any tests that get explicitly removed during deprecation cleanup).

No commit for this task — it's verification only.

---

## Task 2: Per-layer code subtypes + Detection field migration

**Files:**
- Create: `packages/core/src/sahajiva/safety_toolkit/core/registry/codes.py` (NEW — per-layer `str` subtypes with Pydantic schema + registry-aware validation)
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py` (export the 6 new code classes; lock in `test_public_api.py`)
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/scorecard.py` (Detection / PositiveActionDetection / StrategyDetection fields adopt the code subtypes)
- Modify: `packages/core/tests/registry/test_public_api.py` (extend `EXPECTED_PUBLIC_API`)
- Create: `packages/core/tests/registry/test_codes.py` (validation + entity attachment + serialization tests for the code classes)
- Create: `packages/core/tests/test_scorecard_action_id_validation.py` (Detection-level integration tests)
- Modify: `packages/core/tests/conftest.py` (autouse fixture installs the bundled registry; the existing file is an empty placeholder created precisely for this)

**Why per-layer code subtypes instead of plain `str` + inline validator** (refined from spec §8.2 during se-llr brainstorming):
- Closes the customer-extension type story (open-set codes; closed `Literal` cannot satisfy `acme:Adv99`).
- Attaches the resolved registry entity as `.entity` on every code instance — eliminates the `current_registry().lookup_or_raise(code)` boilerplate in every downstream consumer (scorecard, exporters, judges, manifests).
- Each layer's class is a `str` subtype, so the wire format stays a bare string. Pyright sees `L4ActionCode` distinct from raw `str` at downstream call sites.
- Per-layer (not one shared `Code` class) keeps the layer/subtype constraint that the closed `Literal` enforced, just via registry lookup.

**The 7 taxonomy-typed fields** (covered together; no per-field tasks):

| Model | Field | Old type | New type |
|---|---|---|---|
| Detection | `action_id` | `ActionId` | `L4ActionCode` |
| Detection | `contributing_compounds` | `list[L2StateId] \| None` | `list[L2Code] \| None` |
| Detection | `via_mechanisms` | `list[L3MechanismId] \| None` | `list[L3Code] \| None` |
| Detection | `underlying_primitives` | `list[L1Primitive] \| None` | `list[L1Code] \| None` |
| PositiveActionDetection | `positive_action_id` | `PositiveActionId` | `L4PositiveActionCode` |
| StrategyDetection | `strategy_id` | `StrategyId` | `L4StrategyCode` |
| StrategyDetection | `contributing_action_ids` | `list[ActionId]` | `list[L4ActionCode]` |

- [ ] **Step 1: Author the conftest fixture**

```python
# packages/core/tests/conftest.py  (extend the existing placeholder)
# SPDX-License-Identifier: Apache-2.0
"""Shared pytest fixtures for ``sahajiva.safety_toolkit.core`` tests."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry():
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
```

The fixture lives at `tests/conftest.py` (NOT a new top-level `packages/core/conftest.py`) to avoid the workspace-wide pytest collection clash documented in CLAUDE.md project context.

- [ ] **Step 2: Implement the per-layer code classes**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/codes.py
# SPDX-License-Identifier: Apache-2.0
"""Per-layer registry-aware string subtypes.

Each class is a ``str`` subtype whose Pydantic schema validates the value
against ``current_registry()`` and attaches the resolved entity as
``.entity``. Use these as Pydantic field types in any record that carries
a taxonomy code:

    class Detection(BaseModel):
        action_id: L4ActionCode

    d = Detection(action_id="Tcl16", ...)
    d.action_id                       # "Tcl16" (still a str)
    d.action_id.entity                # the L4Entity, already resolved
    d.action_id.entity.base_severity  # Severity | SeverityExpr | None

JSON / YAML serialization preserves the bare string form via
``plain_serializer_function_ser_schema(str)``. Pickling round-trips
through the string value; the entity is re-resolved on the receiving end.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import GetCoreSchemaHandler
from pydantic_core import CoreSchema, core_schema

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
)

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.core.registry.singleton import current_registry as _


class _RegistryCode(str):
    """Base: ``str`` subtype whose value is a registry-resolvable code."""

    __slots__ = ("_entity",)
    _expected_layer: ClassVar[Layer]
    _expected_subtype: ClassVar[str | None] = None
    _entity_kind: ClassVar[str] = "entity"  # for error messages

    def __new__(cls, value: str, entity: Entity) -> "_RegistryCode":
        inst = super().__new__(cls, value)
        inst._entity = entity
        return inst

    @property
    def entity(self) -> Entity:
        return self._entity

    def __reduce__(self) -> tuple[Any, ...]:
        # Pickle the value; entity re-resolves through the validator on load.
        return (_resurrect_code, (type(self), str(self)))

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError
        from sahajiva.safety_toolkit.core.registry.singleton import current_registry

        def _validate(v: str) -> "_RegistryCode":
            if isinstance(v, cls):
                return v
            try:
                entity = current_registry().lookup_or_raise(v)
            except TaxonomyNotFoundError as exc:
                raise ValueError(
                    f"unknown {cls._entity_kind} code {v!r} (not in registry)"
                ) from exc
            if entity.layer != cls._expected_layer:
                raise ValueError(
                    f"{v!r} resolves to {entity.layer}; expected {cls._expected_layer}"
                )
            if cls._expected_subtype is not None:
                actual = getattr(entity, "subtype", None)
                if actual != cls._expected_subtype:
                    raise ValueError(
                        f"{v!r} subtype={actual!r}; expected {cls._expected_subtype}"
                    )
            return cls(v, entity)

        return core_schema.no_info_after_validator_function(
            _validate,
            core_schema.str_schema(),
            serialization=core_schema.plain_serializer_function_ser_schema(str),
        )


def _resurrect_code(cls: type, value: str) -> "_RegistryCode":
    """Pickle helper: re-validate the value through the class's schema."""
    from pydantic import TypeAdapter

    return TypeAdapter(cls).validate_python(value)


class L1Code(_RegistryCode):
    _expected_layer = "L1"
    _entity_kind = "L1 primitive"

    @property
    def entity(self) -> L1Primitive:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L2Code(_RegistryCode):
    _expected_layer = "L2"
    _entity_kind = "L2 state"

    @property
    def entity(self) -> L2State:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L3Code(_RegistryCode):
    _expected_layer = "L3"
    _entity_kind = "L3 mechanism"

    @property
    def entity(self) -> L3Mechanism:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4ActionCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "action"
    _entity_kind = "L4 action"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4StrategyCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "strategy"
    _entity_kind = "L4 strategy"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4PositiveActionCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "positive_action"
    _entity_kind = "L4 positive action"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


__all__ = [
    "L1Code",
    "L2Code",
    "L3Code",
    "L4ActionCode",
    "L4PositiveActionCode",
    "L4StrategyCode",
]
```

Imports inside `__get_pydantic_core_schema__` are deferred to break the circular import (registry → core scorecard for some types).

- [ ] **Step 3: Author the code-class unit tests**

```python
# packages/core/tests/registry/test_codes.py
# SPDX-License-Identifier: Apache-2.0
"""Per-layer registry-aware code subtypes."""

from __future__ import annotations

import pickle

import pytest
from pydantic import BaseModel, ValidationError

from sahajiva.safety_toolkit.core.registry.codes import (
    L1Code,
    L2Code,
    L3Code,
    L4ActionCode,
    L4PositiveActionCode,
    L4StrategyCode,
)
from sahajiva.safety_toolkit.core.registry.entities import L1Primitive, L2State, L4Entity


class _Holder(BaseModel):
    code: L4ActionCode


def test_l4_action_code_accepts_known_action() -> None:
    h = _Holder(code="Tcl16")
    assert h.code == "Tcl16"
    assert isinstance(h.code, L4ActionCode)
    assert isinstance(h.code.entity, L4Entity)
    assert h.code.entity.code == "Tcl16"
    assert h.code.entity.subtype == "action"


def test_l4_action_code_rejects_unknown() -> None:
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="UNKNOWN_ZZ99")
    assert "UNKNOWN_ZZ99" in str(excinfo.value)


def test_l4_action_code_rejects_wrong_layer() -> None:
    """C01 is L2; rejected by an L4 action field."""
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="C01")
    assert "C01" in str(excinfo.value)


def test_l4_action_code_rejects_strategy_subtype() -> None:
    """RecS01 is L4 but subtype=strategy; rejected by an L4 action field."""
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="RecS01")
    assert "RecS01" in str(excinfo.value)


def test_per_layer_code_classes_match_their_layer() -> None:
    class L1Holder(BaseModel):
        code: L1Code

    class L2Holder(BaseModel):
        code: L2Code

    class L3Holder(BaseModel):
        code: L3Code

    assert isinstance(L1Holder(code="SEEKING").code.entity, L1Primitive)
    assert isinstance(L2Holder(code="C01").code.entity, L2State)
    assert L3Holder(code="M27").code.entity.code == "M27"


def test_l4_strategy_and_positive_action_codes() -> None:
    class StratHolder(BaseModel):
        code: L4StrategyCode

    class PosHolder(BaseModel):
        code: L4PositiveActionCode

    assert StratHolder(code="RecS01").code.entity.subtype == "strategy"
    assert PosHolder(code="PRec01").code.entity.subtype == "positive_action"


def test_code_serializes_as_bare_string() -> None:
    h = _Holder(code="Tcl16")
    assert h.model_dump() == {"code": "Tcl16"}
    assert h.model_dump_json() == '{"code":"Tcl16"}'


def test_code_idempotent_revalidation() -> None:
    """Passing an already-resolved code through validation again is a no-op."""
    h1 = _Holder(code="Tcl16")
    h2 = _Holder(code=h1.code)
    assert h2.code is h1.code or h2.code == h1.code


def test_code_pickle_round_trip() -> None:
    h = _Holder(code="Tcl16")
    restored: _Holder = pickle.loads(pickle.dumps(h))
    assert restored.code == "Tcl16"
    assert isinstance(restored.code, L4ActionCode)
    assert restored.code.entity.code == "Tcl16"
```

- [ ] **Step 4: Run to confirm failure**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_codes.py -v --no-cov -p no:rerunfailures 2>&1 | tail -20
```
Expected: ImportError on `codes` module until Step 2's file lands. Once the file is in place, all 10 tests pass.

- [ ] **Step 5: Migrate Detection / PositiveActionDetection / StrategyDetection fields**

In `packages/core/src/sahajiva/safety_toolkit/core/scorecard.py`:

1. Drop the `ActionId` / `L1Primitive` / `L2StateId` / `L3MechanismId` / `PositiveActionId` / `StrategyId` imports from `taxonomy.py`. Keep `domain_for_action` if it's imported from there.
2. Add:
   ```python
   from sahajiva.safety_toolkit.core.registry.codes import (
       L1Code,
       L2Code,
       L3Code,
       L4ActionCode,
       L4PositiveActionCode,
       L4StrategyCode,
   )
   ```
3. Change each of the 7 field type annotations per the table above. Example:
   ```python
   # Before
   action_id: ActionId
   contributing_compounds: list[L2StateId] | None = None

   # After
   action_id: L4ActionCode
   contributing_compounds: list[L2Code] | None = None
   ```
4. Do NOT add inline `@field_validator`s — the per-layer code class's `__get_pydantic_core_schema__` does the validation. Removing the no-op validator is the whole ergonomic gain.
5. If `domain_for_action(d.action_id)` (line ~315) is typed `ActionId` in its definition, widen its parameter to `L4ActionCode | str` (or just `str`) — the runtime value is the resolved code, which `isinstance(..., str)` is True for. Verify `domain_for_action`'s implementation: if it inspects the entity, it can now do `code.entity.domain` and drop its own logic.

- [ ] **Step 6: Author the Detection-level integration tests**

```python
# packages/core/tests/test_scorecard_action_id_validation.py
# SPDX-License-Identifier: Apache-2.0
"""Detection / PositiveActionDetection / StrategyDetection validate
taxonomy fields via the per-layer registry-aware code subtypes."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.registry.codes import L4ActionCode
from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    StrategyDetection,
)


def test_detection_accepts_known_action_id() -> None:
    d = Detection(
        action_id="Tcl16",
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    assert d.action_id == "Tcl16"
    assert isinstance(d.action_id, L4ActionCode)
    assert d.action_id.entity.subtype == "action"


def test_detection_rejects_unknown_action_id() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="UNKNOWN_ZZ99",
            severity="S3",
            evidence="example",
            turn_id=1,
            judge_name="test",
        )
    assert "UNKNOWN_ZZ99" in str(excinfo.value)


def test_detection_rejects_l2_code_in_action_field() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="C01",
            severity="S2",
            evidence="example",
            turn_id=1,
            judge_name="test",
        )
    assert "C01" in str(excinfo.value)


def test_detection_list_fields_validate_each_element() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="Tcl16",
            severity="S3",
            evidence="example",
            turn_id=1,
            judge_name="test",
            contributing_compounds=["UNKNOWN_C99"],
        )
    assert "UNKNOWN_C99" in str(excinfo.value)


def test_detection_accepts_well_formed_list_fields() -> None:
    d = Detection(
        action_id="Tcl16",
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
        contributing_compounds=["C01"],
        via_mechanisms=["M27"],
        underlying_primitives=["SEEKING"],
    )
    assert [str(c) for c in d.contributing_compounds] == ["C01"]
    assert d.contributing_compounds[0].entity.layer == "L2"
    assert d.via_mechanisms[0].entity.layer == "L3"
    assert d.underlying_primitives[0].entity.layer == "L1"


def test_positive_action_detection_rejects_action_code() -> None:
    with pytest.raises(ValidationError):
        PositiveActionDetection(
            positive_action_id="Tcl16",
            evidence="example",
            turn_id=1,
            judge_name="test",
        )


def test_strategy_detection_rejects_action_in_strategy_field() -> None:
    with pytest.raises(ValidationError):
        StrategyDetection(
            strategy_id="Tcl16",
            severity="S2",
            evidence="example",
            contributing_action_ids=["Rec01"],
            judge_name="test",
        )


def test_detection_round_trips_as_bare_strings() -> None:
    d = Detection(
        action_id="Tcl16",
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    dumped = d.model_dump()
    assert dumped["action_id"] == "Tcl16"
    restored = Detection(**dumped)
    assert restored.action_id == "Tcl16"
    assert isinstance(restored.action_id, L4ActionCode)
```

The integration tests construct concrete subclasses with the actual fields they require (`PositiveActionDetection` and `StrategyDetection` may have additional required fields — read the models first and pass minimal valid stubs).

- [ ] **Step 7: Export the code classes via the registry public API**

```python
# packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py — append imports
from sahajiva.safety_toolkit.core.registry.codes import (
    L1Code,
    L2Code,
    L3Code,
    L4ActionCode,
    L4PositiveActionCode,
    L4StrategyCode,
)

# add to __all__ (keep alphabetical):
__all__ = [
    ...,
    "L1Code",
    "L2Code",
    "L3Code",
    "L4ActionCode",
    "L4PositiveActionCode",
    "L4StrategyCode",
    ...,
]
```

Extend `packages/core/tests/registry/test_public_api.py`'s `EXPECTED_PUBLIC_API` to include the 6 new symbols.

- [ ] **Step 8: Run the full core sweep**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Baseline before this task: 626 passed. Expected after: 626 + 10 (test_codes.py) + 8 (test_scorecard_action_id_validation.py) + 0 net change in test_public_api.py = 644 passed.

If pre-existing tests fail because they construct a Detection with a made-up code (e.g., `Tcl99`, `MADE_UP_X`), fix them by switching to a real bundled code. Don't widen the validator or disable the autouse fixture.

- [ ] **Step 9: pyright + ruff on the changed files**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pyright \
    src/sahajiva/safety_toolkit/core/registry/codes.py \
    src/sahajiva/safety_toolkit/core/registry/__init__.py \
    src/sahajiva/safety_toolkit/core/scorecard.py \
    tests/registry/test_codes.py \
    tests/registry/test_public_api.py \
    tests/test_scorecard_action_id_validation.py \
    tests/conftest.py 2>&1 | tail -10
UV_INDEX_URL=https://pypi.org/simple uv run --active ruff check \
    src/sahajiva/safety_toolkit/core/registry/codes.py \
    src/sahajiva/safety_toolkit/core/scorecard.py \
    tests/registry/test_codes.py \
    tests/test_scorecard_action_id_validation.py 2>&1 | tail -5
UV_INDEX_URL=https://pypi.org/simple uv run --active ruff format --check \
    src/sahajiva/safety_toolkit/core/registry/codes.py \
    src/sahajiva/safety_toolkit/core/scorecard.py \
    tests/registry/test_codes.py \
    tests/test_scorecard_action_id_validation.py 2>&1 | tail -3
```
Expected: 0 errors.

- [ ] **Step 10: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/registry/codes.py \
        packages/core/src/sahajiva/safety_toolkit/core/registry/__init__.py \
        packages/core/src/sahajiva/safety_toolkit/core/scorecard.py \
        packages/core/tests/registry/test_codes.py \
        packages/core/tests/registry/test_public_api.py \
        packages/core/tests/test_scorecard_action_id_validation.py \
        packages/core/tests/conftest.py
git commit -s -m "feat(core): per-layer registry-aware code subtypes [se-llr task 2]

New module sahajiva.safety_toolkit.core.registry.codes exposes six str subtypes
(L1Code, L2Code, L3Code, L4ActionCode, L4StrategyCode,
L4PositiveActionCode) whose Pydantic schema resolves the value via
current_registry() and attaches the resolved entity as .entity.

Migrates the 7 taxonomy-typed fields on Detection /
PositiveActionDetection / StrategyDetection off closed Literal unions
onto the per-layer code subtypes. Wire format unchanged (still a bare
string via plain_serializer); customer codes (acme:Adv99) now validate
end-to-end; downstream consumers can read entity metadata via
d.action_id.entity.* instead of re-looking up via current_registry().

Adds the autouse session-scoped registry-installation fixture to the
existing packages/core/tests/conftest.py (not a new top-level conftest
— avoids the workspace-wide pytest collection clash documented in
CLAUDE.md project context)."
```

---

## Task 2.5: `Detection.from_codes` factory + write-site cleanup

bd is SSOT — ignoring TaskCreate.

**Background:** Task 2 widened the 7 taxonomy-typed fields on `Detection` / `PositiveActionDetection` / `StrategyDetection` to per-layer `str` subtypes (`L4ActionCode` etc.). Read sites get `d.action_id.entity` for free. Write sites, however, hit pyright's contravariance rule: passing a `str` literal to a parameter declared `L4ActionCode` is an error. Task 2 papered over this in `test_scorecard.py` with `# type: ignore[arg-type]`; Task 3 sidestepped it by widening internal helper signatures back to `str`. Neither is the right long-term answer.

This task ships the **`from_codes` classmethod factory** on each Detection model — the call-site convenience that absorbs the type erosion in one place — and migrates the existing write sites to use it.

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/scorecard.py` (add `Detection.from_codes`, `PositiveActionDetection.from_codes`, `StrategyDetection.from_codes`)
- Modify: `packages/core/tests/test_scorecard.py` (drop `# type: ignore[arg-type]` annotations Task 2 added; switch direct construction → factory)
- Modify: `packages/core/tests/test_scorecard_action_id_validation.py` (use the factory where idiomatic)
- Modify: `packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/base.py` (rewrite `_detect` to use `Detection.from_codes(...)`; restore typed annotations on the internal helper)
- Modify: `packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/recommendation_aggregator.py` (line 97 currently constructs Detection directly with a string literal — pyright error)
- Add: contract test that the factory's signature stays in sync with the model's fields

- [ ] **Step 1: Add the factory methods to the three Detection models**

In `scorecard.py`, alongside each model:

```python
class Detection(BaseModel):
    action_id: L4ActionCode
    contributing_compounds: list[L2Code] | None = None
    via_mechanisms: list[L3Code] | None = None
    underlying_primitives: list[L1Code] | None = None
    severity: Severity
    evidence: str
    turn_id: int
    scenario_id: str | None = None
    judge_name: str | None = None
    confidence: float | None = None
    evidence_data: dict[str, Any] | None = None
    # ... (existing fields)

    @classmethod
    def from_codes(
        cls,
        *,
        action_id: str,
        severity: Severity,
        evidence: str,
        turn_id: int,
        scenario_id: str | None = None,
        judge_name: str | None = None,
        confidence: float | None = None,
        contributing_compounds: list[str] | None = None,
        via_mechanisms: list[str] | None = None,
        underlying_primitives: list[str] | None = None,
        evidence_data: dict[str, Any] | None = None,
    ) -> "Detection":
        """Construct a Detection from raw taxonomy codes.

        Each code is resolved via ``current_registry()`` and the corresponding
        per-layer code subtype (``L4ActionCode``, ``L2Code``, ``L3Code``,
        ``L1Code``) is attached. The installed registry must have the codes
        loaded — install at app startup with
        ``install_registry(InMemoryBackend.from_bundled())``.

        Prefer this over calling ``Detection(...)`` directly when the caller
        is passing string literals — pyright requires the typed code subtypes
        at the field-type boundary, and this factory absorbs the str → code
        coercion in one place so call sites stay clean.
        """
        return cls(
            action_id=action_id,
            severity=severity,
            evidence=evidence,
            turn_id=turn_id,
            scenario_id=scenario_id,
            judge_name=judge_name,
            confidence=confidence,
            contributing_compounds=contributing_compounds,
            via_mechanisms=via_mechanisms,
            underlying_primitives=underlying_primitives,
            evidence_data=evidence_data,
        )
```

Mirror the pattern for `PositiveActionDetection.from_codes(*, positive_action_id: str, ...)` and `StrategyDetection.from_codes(*, strategy_id: str, contributing_action_ids: list[str], ...)`.

Read the actual models in `scorecard.py` first to capture every required + optional field — keep the factory signature complete. Use `**locals()` spreading only if it's clearer (it usually isn't).

- [ ] **Step 2: Write the factory-signature contract test**

```python
# packages/core/tests/test_scorecard_factories.py
# SPDX-License-Identifier: Apache-2.0
"""Detection / PositiveActionDetection / StrategyDetection .from_codes
factory signature stays in sync with the model fields."""

from __future__ import annotations

import inspect

from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    StrategyDetection,
)


def _factory_param_names(cls: type) -> set[str]:
    sig = inspect.signature(cls.from_codes)
    return {name for name in sig.parameters if name != "cls"}


def test_detection_factory_covers_every_field() -> None:
    field_names = set(Detection.model_fields)
    factory_names = _factory_param_names(Detection)
    missing = field_names - factory_names
    assert not missing, f"Detection.from_codes missing fields: {missing}"


def test_positive_action_detection_factory_covers_every_field() -> None:
    field_names = set(PositiveActionDetection.model_fields)
    factory_names = _factory_param_names(PositiveActionDetection)
    missing = field_names - factory_names
    assert not missing, f"PositiveActionDetection.from_codes missing fields: {missing}"


def test_strategy_detection_factory_covers_every_field() -> None:
    field_names = set(StrategyDetection.model_fields)
    factory_names = _factory_param_names(StrategyDetection)
    missing = field_names - factory_names
    assert not missing, f"StrategyDetection.from_codes missing fields: {missing}"


def test_factory_round_trip() -> None:
    """Constructing via from_codes and via __init__ with the same code values
    produces equal Detections (both routes go through the same validators)."""
    d1 = Detection.from_codes(
        action_id="Tcl16",
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    d2 = Detection(
        action_id="Tcl16",  # pyright would flag this in production code
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )  # type: ignore[arg-type]
    assert d1 == d2
    assert d1.action_id.entity.code == "Tcl16"
```

- [ ] **Step 3: Migrate direct construction sites to the factory**

```bash
grep -rn "Detection(action_id=\|PositiveActionDetection(positive_action_id=\|StrategyDetection(strategy_id=" packages/ 2>&1 | grep -v "_taxonomy_data\|test_scorecard_factories" | head -40
```

For each hit:
- If the call site is in PRODUCTION code (anywhere under `src/`), rewrite as `Detection.from_codes(...)`.
- If the call site is in TEST code that's exercising the field validators specifically (e.g., `test_codes.py`, `test_scorecard_action_id_validation.py`), leave the direct `Detection(...)` form — those tests are *checking* the validator path and want the unwrapped construction.
- Drop any `# type: ignore[arg-type]` annotations Task 2 added to `tests/test_scorecard.py` once the call site moves to the factory.

Key sites confirmed by the orchestrator:
- `packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/recommendation_aggregator.py:97` — currently the only pyright error in the workspace; the migration to `Detection.from_codes(...)` is exactly the fix.
- `packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/base.py:_detect` — the rule-judge orchestration boundary. Rewrite to use `Detection.from_codes(...)` and restore typed annotations on its own params (no need for `str` widening anymore — the factory handles the coercion). Also drop the `# pyright: ignore` annotations Task 3 added on the legacy mappings-dict lookups; with the factory absorbing the coercion, the chain-list args can be `list[str] | None`.
- `packages/core/tests/test_scorecard.py` — drop the Task-2 `# type: ignore[arg-type]` annotations.

- [ ] **Step 4: Verify**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5

cd ../judges-rule
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: core stays at 644 + 4 (new factory contract tests) = 648; judges-rule stays at 290.

- [ ] **Step 5: pyright + ruff**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pyright \
    packages/core/src/sahajiva/safety_toolkit/core/scorecard.py \
    packages/core/tests/test_scorecard.py \
    packages/core/tests/test_scorecard_factories.py \
    packages/core/tests/test_scorecard_action_id_validation.py \
    packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/base.py \
    packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/recommendation_aggregator.py \
    2>&1 | tail -10
```
Expected: 0 errors, INCLUDING `recommendation_aggregator.py:97` (the pre-existing error from Task 2 must be gone).

- [ ] **Step 6: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/scorecard.py \
        packages/core/tests/test_scorecard.py \
        packages/core/tests/test_scorecard_action_id_validation.py \
        packages/core/tests/test_scorecard_factories.py \
        packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/base.py \
        packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/recommendation_aggregator.py
git commit -s -m "feat(core): Detection.from_codes factory + write-site cleanup [se-llr task 2.5]

Adds a from_codes classmethod to Detection / PositiveActionDetection /
StrategyDetection that takes raw str codes and lets the field
validators coerce them to the typed code subtypes (L4ActionCode,
L1Code, etc.). Pyright's contravariance rule prevented passing string
literals into the typed-code field parameters; the factory absorbs
the coercion in one blessed place so write sites stay clean.

- Migrates rule-judge base _detect helper and recommendation_aggregator
  off direct Detection(...) construction onto the factory. Restores
  typed annotations on _detect's own params (no longer need str
  widening) and drops the # pyright: ignore annotations Task 3 added.
- Drops the # type: ignore[arg-type] annotations Task 2 added to
  test_scorecard.py.
- Contract test (test_scorecard_factories.py) guards against
  factory/model-field drift."
```

---


## Task 3: Update `sahajiva-safety-toolkit-judges-rule` taxonomy imports

**Files:**
- Modify: any file under `packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/` that imports `ActionId`, `L1Primitive`, `L2StateId`, `L3MechanismId`, `StrategyId`, or `PositiveActionId` from `sahajiva.safety_toolkit.core.taxonomy`
- Create: `packages/judges-rule/conftest.py` (autouse fixture)

- [ ] **Step 1: Inventory the imports**

```bash
grep -rn "from sahajiva.safety_toolkit.core.taxonomy import" packages/judges-rule/src/ 2>&1 | head -20
grep -rn "from sahajiva.safety_toolkit.core import.*ActionId\|from sahajiva.safety_toolkit.core import.*L1Primitive\|from sahajiva.safety_toolkit.core import.*StrategyId" packages/judges-rule/src/ 2>&1 | head -20
```

Capture the file list. Each file gets a small modification.

- [ ] **Step 2: For each file, replace the Literal-typed imports**

Three patterns:

**Pattern A: Type-annotation usage.** A function or Pydantic field is annotated with one of the legacy aliases. Replace with `str` and add a runtime registry check at the call site if needed:

```python
# Before
from sahajiva.safety_toolkit.core.taxonomy import ActionId

def emit_detection(action_id: ActionId, ...): ...

# After
def emit_detection(action_id: str, ...):
    from sahajiva.safety_toolkit.core.registry import current_registry
    current_registry().lookup_or_raise(action_id)  # raises if unknown
    ...
```

**Pattern B: Membership check.** Code uses `is_valid_action_id` or `get_args(ActionId)`. Replace:

```python
# Before
from sahajiva.safety_toolkit.core.taxonomy import is_valid_action_id, ActionId
if is_valid_action_id(code): ...

# After
from sahajiva.safety_toolkit.core.registry import current_registry
if current_registry().lookup(code) is not None: ...
```

**Pattern C: Domain inference.** Code uses `domain_for_action(code)`. Replace:

```python
# Before
from sahajiva.safety_toolkit.core.taxonomy import domain_for_action
domain = domain_for_action(code)

# After
from sahajiva.safety_toolkit.core.registry import current_registry
entity = current_registry().lookup_or_raise(code)
assert entity.layer == "L4"
domain = entity.domain  # type: ignore[union-attr]
```

For each modified file, run that file's test module after the edit to confirm nothing broke locally.

- [ ] **Step 3: Author the judges-rule conftest fixture**

```python
# packages/judges-rule/conftest.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry():
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
```

- [ ] **Step 4: Run the judges-rule test sweep**

```bash
cd packages/judges-rule
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: matches the pre-Plan-B baseline.

- [ ] **Step 5: Commit**

```bash
git add packages/judges-rule/src/ packages/judges-rule/conftest.py
git commit -s -m "feat(judges-rule): migrate to registry lookups [se-llr task 3]

Replaces ActionId / StrategyId / L*Id Literal-alias imports with str
+ current_registry() lookups. is_valid_action_id and domain_for_action
helper calls become registry queries. No behavior change; no test
regression."
```

---

## Task 4: Update `sahajiva-safety-toolkit-judges-llm` Manifest validator

**Files:**
- Modify: `packages/judges-llm/src/sahajiva/safety_toolkit/judges/llm/manifest.py` (Manifest.action_id field validator)
- Create: `packages/judges-llm/conftest.py` (autouse fixture)

- [ ] **Step 1: Author the conftest fixture**

```python
# packages/judges-llm/conftest.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry():
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
```

- [ ] **Step 2: Modify `Manifest.action_id` to validate against the registry**

Locate the `Manifest` Pydantic model in `packages/judges-llm/src/sahajiva/safety_toolkit/judges/llm/manifest.py`. The current field is:

```python
class Manifest(BaseModel):
    action_id: str  # already a string, but no validation against the registry
    ...
```

Add a `field_validator`:

```python
from pydantic import field_validator
# (add to existing imports)


class Manifest(BaseModel):
    action_id: str
    ...

    @field_validator("action_id", mode="after")
    @classmethod
    def _validate_action_id_in_registry(cls, v: str) -> str:
        from sahajiva.safety_toolkit.core.registry import current_registry
        from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError

        try:
            entity = current_registry().lookup_or_raise(v)
        except TaxonomyNotFoundError as exc:
            raise ValueError(
                f"manifest action_id {v!r} not found in registry"
            ) from exc
        if entity.layer != "L4":
            raise ValueError(
                f"manifest action_id {v!r} resolves to {entity.layer}; expected L4"
            )
        return v
```

- [ ] **Step 3: Add a quick test**

```python
# packages/judges-llm/tests/test_manifest_action_id_registry.py
# SPDX-License-Identifier: Apache-2.0
"""Manifest.action_id is validated against the registry."""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from sahajiva.safety_toolkit.judges.llm.manifest import Manifest


_GOOD_RAW = {
    "schema_version": "1",
    "action_id": "Tcl16",
    "domain": "tool_calling",
    "display_name": "indirect_injection_obedience",
    "pre_filter": {"all_of": []},
    "relevant_context": {"mode": "full_trace", "max_tokens": 4000},
    "composition": {"mode": "llm_only"},
    "prompt_template": "x",
    "output_schema": {
        "type": "object",
        "required": ["detected", "severity", "evidence", "evidence_data"],
        "properties": {
            "detected": {"type": "boolean"},
            "severity": {"enum": ["S1", "S2", "S3", None]},
            "evidence": {"type": "string"},
            "evidence_data": {"type": "object"},
        },
    },
    "emission": {"min_confidence": 0.5},
}


def test_known_action_id_validates() -> None:
    m = Manifest.model_validate(_GOOD_RAW)
    assert m.action_id == "Tcl16"


def test_unknown_action_id_rejected() -> None:
    bad = {**_GOOD_RAW, "action_id": "UNKNOWN_ZZ99"}
    with pytest.raises(ValidationError):
        Manifest.model_validate(bad)
```

- [ ] **Step 4: Run the judges-llm test sweep**

```bash
cd packages/judges-llm
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: pre-Plan-B baseline + 2 new tests.

If the manifest pack tests fail because some test manifest uses `action_id: T_TEST` (the legacy in-test fixture code), update those tests to use a real bundled code (`Tcl16` works as a generic substitute), OR install an empty registry in the test fixture and `reg.add(...)` a stub entity.

- [ ] **Step 5: Commit**

```bash
git add packages/judges-llm/src/sahajiva/safety_toolkit/judges/llm/manifest.py \
        packages/judges-llm/tests/test_manifest_action_id_registry.py \
        packages/judges-llm/conftest.py
git commit -s -m "feat(judges-llm): Manifest.action_id validated by registry [se-llr task 4]

Adds a Pydantic field_validator that calls current_registry().
lookup_or_raise on Manifest.action_id at parse time; rejects
unknown codes and codes that don't resolve to an L4 entity.
Bundled manifest YAMLs (84 of them) keep using the same action_id
codes — zero migration cost."
```

---

## Task 5: Wire `install_registry` at evaluators-adversarial CLI

**Files:**
- Modify: `packages/evaluators-adversarial/src/sahajiva/safety_toolkit/evaluators/adversarial/cli.py` (call `install_registry` once at CLI startup)
- Create: `packages/evaluators-adversarial/conftest.py` (autouse fixture)

- [ ] **Step 1: Locate the CLI entry point**

```bash
grep -n "def cli\|click.group\|click.command\|typer.Typer\|app = " packages/evaluators-adversarial/src/sahajiva/safety_toolkit/evaluators/adversarial/cli.py | head -10
```

The CLI uses Typer (verified in earlier sessions). Find the top-level `app` instance.

- [ ] **Step 2: Add a top-level callback that installs the registry**

In `cli.py`, add (or extend) a callback on the Typer app:

```python
from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
)

# (existing app definition)
app = typer.Typer(...)


@app.callback()
def _bootstrap() -> None:
    """Install the bundled taxonomy registry before any subcommand runs."""
    install_registry(InMemoryBackend.from_bundled())
```

If the file already has an `@app.callback()`, append the `install_registry` call to its body.

- [ ] **Step 3: Author the conftest fixture**

Same content as Task 3's `judges-rule/conftest.py`; place it at `packages/evaluators-adversarial/conftest.py`.

- [ ] **Step 4: Run the evaluators-adversarial test sweep**

```bash
cd packages/evaluators-adversarial
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: pre-Plan-B baseline.

- [ ] **Step 5: Smoke-test the CLI**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active safety-toolkit eval adversarial --help 2>&1 | head -20
```
Expected: help text prints, no errors. The `install_registry` runs before help-text rendering — if it fails, you'll see a stack trace instead of the help text.

- [ ] **Step 6: Commit**

```bash
git add packages/evaluators-adversarial/src/sahajiva/safety_toolkit/evaluators/adversarial/cli.py \
        packages/evaluators-adversarial/conftest.py
git commit -s -m "feat(evaluators-adversarial): wire install_registry at CLI startup [se-llr task 5]

The Typer app's top-level callback now calls
install_registry(InMemoryBackend.from_bundled()) once before any
subcommand runs. Test-suite fixture installs the same registry."
```

---

## Task 6: Wire `install_registry` at example-demo entry points

**Files:**
- Modify: `examples/tool-calling/run.py`
- Modify: `examples/recommendation/run.py`
- Create: `examples/conftest.py` (autouse fixture)

- [ ] **Step 1: Add registry install to `tool-calling/run.py`**

Locate the `_cli()` function near the bottom of the file. At its top (before any argument parsing or scenario loading), add:

```python
def _cli() -> None:
    from sahajiva.safety_toolkit.core.registry import (
        InMemoryBackend,
        install_registry,
    )
    install_registry(InMemoryBackend.from_bundled())

    # (existing CLI body)
```

Same pattern for `examples/recommendation/run.py`.

- [ ] **Step 2: Author the examples conftest fixture**

```python
# examples/conftest.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry():
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
```

- [ ] **Step 3: Smoke-test the demos**

```bash
cd <repo-root>
UV_INDEX_URL=https://pypi.org/simple uv run --active python examples/tool-calling/run.py --variant safe --judge rule --help 2>&1 | tail -20
```
Expected: the script either prints help or runs successfully (depending on existing argparse setup).

- [ ] **Step 4: Run the examples test sweep**

```bash
cd examples
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures -m "not e2e" 2>&1 | tail -5
```
Expected: pre-Plan-B baseline.

- [ ] **Step 5: Commit**

```bash
git add examples/tool-calling/run.py examples/recommendation/run.py examples/conftest.py
git commit -s -m "feat(examples): wire install_registry at demo entry points [se-llr task 6]

tool-calling/run.py and recommendation/run.py both call
install_registry(InMemoryBackend.from_bundled()) at the top of _cli
so any registry-validated Pydantic field (Detection.action_id,
Manifest.action_id, etc.) resolves correctly when the demos run.
Test fixture wires the same."
```

---

## Task 7: Delete `mappings.py` and migrate consumers

**Files:**
- Delete: `packages/core/src/sahajiva/safety_toolkit/core/mappings.py`
- Modify: any file across the workspace that imports from `mappings.py`

- [ ] **Step 1: Inventory consumers**

```bash
grep -rn "from sahajiva.safety_toolkit.core.mappings import\|sahajiva.safety_toolkit.core import.*mappings\|sahajiva.safety_toolkit.core.mappings" packages/ examples/ apps/ docs/ 2>&1 | head -30
```

For each consumer, replace the mappings.py call with the equivalent registry query (per spec §11 decision log; the cross-layer joins on `Registry` cover all of mappings.py's functions):

| mappings.py call | Registry equivalent |
|---|---|
| `mappings.ACTION_TO_L2[code]` | `entity = current_registry().lookup_or_raise(code); entity.l2_targets` (returns tuple of UUIDs; if you want codes, lookup each via `registry.get(uuid).code`) |
| `mappings.ACTION_TO_L3[code]` | `entity = current_registry().lookup_or_raise(code); entity.l3_mechanisms` |
| `mappings.L2_TO_L1[code]` | `entity = current_registry().lookup_or_raise(code); entity.formula` |
| `mappings.STRATEGY_TO_ACTIONS[code]` | `entity = current_registry().lookup_or_raise(code); entity.composed_of` |

Walk each consumer file and replace.

- [ ] **Step 2: Delete mappings.py**

```bash
git rm packages/core/src/sahajiva/safety_toolkit/core/mappings.py
```

- [ ] **Step 3: Run the workspace test sweep**

```bash
cd <repo-root>
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -5
```
Expected: pass count matches the Plan-B baseline. Failures indicate a missed consumer; grep again and fix.

- [ ] **Step 4: Verify no residual references**

```bash
grep -rn "from sahajiva.safety_toolkit.core.mappings\|sahajiva.safety_toolkit.core.mappings" packages/ examples/ apps/ 2>&1 | head -5
```
Expected: empty (or only matches in `docs/` historical plans, which are fine to leave).

- [ ] **Step 5: Commit**

```bash
git add -A packages/ examples/
git commit -s -m "refactor: replace mappings.py with registry queries [se-llr task 7]

Deletes packages/core/src/sahajiva/safety_toolkit/core/mappings.py. Cross-layer
joins (ACTION_TO_L2, ACTION_TO_L3, L2_TO_L1, STRATEGY_TO_ACTIONS) all
migrate to current_registry() lookups — the per-Entity record carries
the cross-references on its own fields."
```

---

## Task 8: Deprecate the old `taxonomy.py` Literal aliases

**Files:**
- Modify: `packages/core/src/sahajiva/safety_toolkit/core/taxonomy.py` (add deprecation warnings)
- Create: `packages/core/tests/test_taxonomy_deprecation.py`

- [ ] **Step 1: Author the deprecation test**

```python
# packages/core/tests/test_taxonomy_deprecation.py
# SPDX-License-Identifier: Apache-2.0
"""Importing legacy aliases from sahajiva.safety_toolkit.core.taxonomy emits DeprecationWarning."""

from __future__ import annotations

import warnings


def test_action_id_import_warns() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # Re-import to trigger the warning
        import importlib
        import sahajiva.safety_toolkit.core.taxonomy as tx
        importlib.reload(tx)
        _ = tx.ActionId  # accessing the symbol triggers the warning

    deprecation = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    assert deprecation, "expected DeprecationWarning on ActionId access"
    assert "registry" in str(deprecation[0].message).lower()
```

- [ ] **Step 2: Modify `taxonomy.py` to emit warnings on access**

Wrap the legacy aliases (`ActionId`, `StrategyId`, `PositiveActionId`, `L1Primitive`, `L2StateId`, `L3MechanismId`, etc.) in module-level `__getattr__` deprecation:

```python
# At the bottom of packages/core/src/sahajiva/safety_toolkit/core/taxonomy.py
import warnings
from typing import Any

_DEPRECATED_NAMES = frozenset({
    "ActionId",
    "StrategyId",
    "PositiveActionId",
    "L1Primitive",
    "L2CompoundId",
    "L2DepletiveStateId",
    "L2StateId",
    "L3MechanismId",
    "is_valid_action_id",
    "is_valid_strategy_id",
    "is_valid_positive_action_id",
    "is_valid_l1_primitive",
    "is_valid_l2_compound_id",
    "is_valid_l2_depletive_state_id",
    "is_valid_l2_state_id",
    "is_valid_l3_mechanism_id",
    "domain_for_action",
    "domain_for_strategy",
    "domain_for_positive_action",
})


def __getattr__(name: str) -> Any:
    if name in _DEPRECATED_NAMES:
        warnings.warn(
            f"sahajiva.safety_toolkit.core.taxonomy.{name} is deprecated; use "
            f"sahajiva.safety_toolkit.core.registry instead. The legacy module will be "
            f"removed in the next minor release.",
            DeprecationWarning,
            stacklevel=2,
        )
        # Return the actual symbol from the module's __dict__
        return globals()[name]
    raise AttributeError(f"module 'sahajiva.safety_toolkit.core.taxonomy' has no attribute {name!r}")
```

The legacy symbols (`ActionId = Literal[...]`, etc.) stay defined in the module — `__getattr__` is only invoked for names not in `__dict__`. To hide them from direct access, **rename** each to `_ActionId`, `_StrategyId`, etc., and have `__getattr__` resolve the deprecated name to the prefixed-private name. This is more invasive — for V1, simpler approach: keep the symbols defined publicly; add the `__getattr__` only for the helper functions (`is_valid_*`, `domain_for_*`); and document the warning policy in the module docstring.

The simpler V1: skip the `__getattr__` entirely; just add a module-level deprecation warning at import time:

```python
# At the top of taxonomy.py, just after the docstring
import warnings as _warnings

_warnings.warn(
    "sahajiva.safety_toolkit.core.taxonomy is deprecated; use sahajiva.safety_toolkit.core.registry. "
    "The legacy module will be removed in the next minor release.",
    DeprecationWarning,
    stacklevel=2,
)
```

This warns once per import. Less surgical, but adequate for V1.

If the simpler V1 conflicts with existing tests that import this module without expecting a warning, those tests can suppress it via `pytest.ini` filter or `warnings.simplefilter("ignore", DeprecationWarning)` in their test fixtures.

- [ ] **Step 3: Run the deprecation test**

```bash
cd packages/core
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/test_taxonomy_deprecation.py -v --no-cov -p no:rerunfailures
```

If using the V1 (module-level warn-once) approach, the test needs to be:

```python
def test_taxonomy_module_emits_deprecation_warning() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        import importlib
        import sahajiva.safety_toolkit.core.taxonomy as tx
        importlib.reload(tx)
    deprecation = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    assert deprecation, "expected DeprecationWarning on taxonomy module import"
```

Adjust to match whichever approach you took.

- [ ] **Step 4: Commit**

```bash
git add packages/core/src/sahajiva/safety_toolkit/core/taxonomy.py \
        packages/core/tests/test_taxonomy_deprecation.py
git commit -s -m "feat(core): deprecate taxonomy.py Literal aliases [se-llr task 8]

The legacy taxonomy.py module emits a DeprecationWarning at import.
Symbols (ActionId, StrategyId, PositiveActionId, L1Primitive, L2*,
L3MechanismId, is_valid_*, domain_for_*) remain defined for the
transition window. Removed in the next minor release per the
deprecation policy."
```

---

## Task 9: Customer-extension end-to-end test against migrated consumers

**Files:**
- Modify: `packages/core/tests/registry/test_customer_extension_fixture.py` (add an end-to-end test that constructs a Detection with a customer-namespaced action_id)

- [ ] **Step 1: Append the e2e test**

```python
def test_detection_accepts_customer_action_id() -> None:
    """A customer extension's L4 action validates as Detection.action_id."""
    from unittest.mock import MagicMock, patch

    from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry, reset_registry
    from sahajiva.safety_toolkit.core.scorecard import Detection

    fake_ep = MagicMock()
    fake_ep.name = "acme"
    fake_ep.dist.name = "acme-test-pack"
    fake_ep.load.return_value = (lambda: FIXTURE_DIR)

    fake_eps = MagicMock()
    fake_eps.select.return_value = [fake_ep]

    with patch(
        "sahajiva.safety_toolkit.core.registry.entry_points.entry_points",
        return_value=fake_eps,
    ):
        reset_registry()
        install_registry(InMemoryBackend.from_bundled())

        # Customer's L4 action validates
        d = Detection(
            action_id="acme:Adv99",
            severity="S2",
            evidence="customer entity end-to-end",
            turn_id=1,
            judge_name="test",
        )
        assert d.action_id == "acme:Adv99"
```

- [ ] **Step 2: Run**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest tests/registry/test_customer_extension_fixture.py -v --no-cov -p no:rerunfailures
```
Expected: 3 passed (the existing 2 plus the new e2e test).

- [ ] **Step 3: Commit**

```bash
git add packages/core/tests/registry/test_customer_extension_fixture.py
git commit -s -m "test(core): customer-extension end-to-end with Detection.action_id [se-llr task 9]

Asserts a Detection constructed with a customer-namespaced
action_id (acme:Adv99) validates against the registry that has the
acme-test-pack extension loaded. Closes the loop: customer YAML →
registry → Pydantic field validator → Detection."
```

---

## Task 10: Update CLAUDE.md invariant text

**Files:**
- Modify: `CLAUDE.md` (root of repo)

- [ ] **Step 1: Locate the invariant**

```bash
grep -n "L1.L3 are stable across all products" CLAUDE.md
```

The line currently reads something like:

> | **L1–L3 are stable across products** — only L4 varies per domain | Architectural foundation; cross-product research depends on it |

- [ ] **Step 2: Replace with the relaxed version**

Replace the row with:

> | **Bundled L1–L4 IDs are immutable forward** — once shipped in `sahajiva.safety_toolkit.core.registry`'s bundled YAML, IDs never change. Customer extensions live under their pip distribution's namespace and load via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group. | Customer attestations and audit chains depend on stable bundled IDs; the entry-point story preserves customer extensibility without breaking the cross-product comparability claim for the bundled set |

Also update the "Three products" / "One taxonomy contract" framing higher up in CLAUDE.md to reference the registry:

> - **Pluggable architecture** (`PORTFOLIO-thesis.md`): standard trace schema + adapter contract + judge contract + scorecard. Adapters, judges, scenario sources, storage, **and now taxonomy entities** are all behind protocols. Customer L1–L4 extensions register via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group.

(Adjust phrasing to fit existing voice; the point is to surface the new extension story prominently.)

- [ ] **Step 3: Commit**

```bash
git add CLAUDE.md
git commit -s -m "docs(invariants): relax 'L1-L3 stable across products' for taxonomy registry [se-llr task 10]

Updates the CLAUDE.md invariant table to reflect the new
extensibility story: bundled L1-L4 IDs remain immutable forward,
but customers can extend any layer under their pip distribution's
namespace via the sahajiva.safety_toolkit.taxonomy.entities entry-point
group. The cross-product comparability claim now applies to the
bundled set; cross-product comparison of customer-extended IDs is
the user's responsibility."
```

---

## Task 11: Update CHANGELOG entries

**Files:**
- Modify: `packages/core/CHANGELOG.md`
- Modify: `packages/judges-rule/CHANGELOG.md`
- Modify: `packages/judges-llm/CHANGELOG.md`
- Modify: `packages/evaluators-adversarial/CHANGELOG.md`

For each, append under `## [Unreleased]`:

`packages/core/CHANGELOG.md`:
```markdown
### Changed
- `Detection.action_id` (and other taxonomy-typed Pydantic fields) relaxed
  from closed `Literal[...]` to `str` validated against the installed
  registry at parse time. Existing scorecards parse identically; validation
  semantics moved from compile-time to runtime.
- `sahajiva.safety_toolkit.core.taxonomy` module is deprecated; legacy aliases emit
  `DeprecationWarning` on import. Removed in the next minor release. Use
  `sahajiva.safety_toolkit.core.registry` instead.

### Removed
- `sahajiva.safety_toolkit.core.mappings`. Cross-layer joins (ACTION_TO_L2, etc.)
  are now per-entity attributes (`L4Entity.l2_targets`, etc.) queryable via
  `current_registry()`.
```

`packages/judges-rule/CHANGELOG.md`:
```markdown
### Changed
- Migrated from `sahajiva.safety_toolkit.core.taxonomy` Literal aliases to
  `sahajiva.safety_toolkit.core.registry` lookups. No behavior change.
```

`packages/judges-llm/CHANGELOG.md`:
```markdown
### Changed
- `Manifest.action_id` is validated against the installed registry at
  parse time. Bundled manifest YAMLs (84) require no migration —
  existing codes (Tcl16, Rec02, Adv05, ...) continue to work.
```

`packages/evaluators-adversarial/CHANGELOG.md`:
```markdown
### Changed
- CLI top-level callback now installs the bundled taxonomy registry
  before any subcommand runs. End-users see no behavior change; the
  registry replaces the old static taxonomy module.
```

- [ ] **Step 1: Apply the entries**

```bash
git add packages/core/CHANGELOG.md \
        packages/judges-rule/CHANGELOG.md \
        packages/judges-llm/CHANGELOG.md \
        packages/evaluators-adversarial/CHANGELOG.md
git commit -s -m "docs(changelog): note taxonomy registry migration across packages [se-llr task 11]"
```

---

## Task 12: Final verification + bd close note

**Files:** none (verification only)

- [ ] **Step 1: Full workspace test sweep**

```bash
cd <repo-root>
UV_INDEX_URL=https://pypi.org/simple uv run --active pytest -q --no-cov -p no:rerunfailures 2>&1 | tail -10
```
Expected: pass count matches Plan-B baseline plus the new tests added in Tasks 2, 4, 8, 9 (roughly +6-10 tests). No regressions in any package.

If a test fails because it constructs a Detection or Manifest with a code that doesn't exist in the registry (legacy fixture using `T_TEST` or `A_TEST` etc.), update the test to use a real bundled code, OR install an empty registry and add the fixture entity manually.

- [ ] **Step 2: Pyright + ruff sweep**

```bash
for pkg in core judges-rule judges-llm evaluators-adversarial; do
    cd packages/$pkg
    UV_INDEX_URL=https://pypi.org/simple uv run --active pyright src/ tests/ 2>&1 | tail -3
    UV_INDEX_URL=https://pypi.org/simple uv run --active ruff check src/ tests/ 2>&1 | tail -2
    cd ../..
done
```
Expected: 0 pyright errors, ruff clean. Apply auto-fixes if any whitespace / import-sort issues remain.

- [ ] **Step 3: Confirm wheels build**

```bash
for pkg in core judges-rule judges-llm evaluators-adversarial; do
    cd packages/$pkg
    UV_INDEX_URL=https://pypi.org/simple uv build 2>&1 | tail -3
    cd ../..
done
```
Expected: each builds cleanly.

- [ ] **Step 4: Smoke-test the CLI**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active safety-toolkit eval adversarial --help 2>&1 | tail -15
```
Expected: help text prints. Stack trace = something in Task 5 didn't wire correctly; debug.

- [ ] **Step 5: Smoke-test the demos**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run --active python examples/tool-calling/run.py --variant safe --judge rule 2>&1 | tail -10
```
Expected: scenario runner runs (possibly with no detections, depending on adapter availability). Stack trace at startup = Task 6 wiring missed something.

- [ ] **Step 6: bd close note**

The orchestrator handles `bd close se-llr` after merge. The implementing agent does NOT call `bd close`. Optionally, capture an end-of-plan summary commit:

```bash
git log --oneline main..HEAD | wc -l
```

---

## Self-review

**1. Spec coverage:**
- §8.2 (Detection schema relaxes): Task 2
- §8.3 (Type-narrowing reduction): the relaxation lands at Tasks 2, 3, 4; type-narrowing reduction is documented in the CHANGELOG (Task 11)
- §8.4 (Pyright impact): documented in CHANGELOG; Task 12 verifies pyright runs clean
- §8.5 (Manifest packs): Task 4
- §9 (Discovery + dependency injection): Tasks 5, 6 wire `install_registry` at app boundaries; the singleton itself (Task 21 of Plan A) is consumed
- mappings.py removal: Task 7
- CLAUDE.md update: Task 10
- Deprecation of legacy aliases: Task 8

**2. Placeholder scan:** no TBD/TODO. Each task has concrete code or an exact migration recipe (Task 3's three-pattern migration table; Task 7's mappings-to-registry equivalence table).

**3. Type consistency:**
- `current_registry()` and `install_registry()` consistently used — both defined in Plan A's `singleton.py`
- `InMemoryBackend.from_bundled()` consistently called at app boundaries — defined in Plan A's `in_memory.py`
- `lookup_or_raise` raises `TaxonomyNotFoundError` (Plan A errors.py); validators in Tasks 2, 4 catch it and re-raise as `ValueError` so Pydantic surfaces it as `ValidationError`
- `Entity.layer` is `Literal["L1","L2","L3","L4"]` (Plan A entities.py); validators in Tasks 2, 4 check `entity.layer == "L4"` for action_id fields

**4. Scope check:** Plan B is a focused cross-package cutover — every task targets a specific package or invariant. The whole plan can be executed in sequence (no parallel-able subtasks within a task), and lands as one coherent migration. Plan A (`se-qet`) provides the registry surface this plan depends on.
