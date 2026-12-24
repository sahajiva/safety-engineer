# Task 3a: Taxonomy IDs + validators (L1, L2, L3, L4)

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold-and-errors) must close first
> **Parallelizable with:** task 2 (trace-schema), task 6 (config-types)
> **Companion task:** task 3b (taxonomy-mappings) — depends on this; ships separately

---

## 1. Scope

Implement the typed registry of all taxonomy IDs across all four layers (L1 primitives, L2 states, L3 mechanisms, L4 actions/strategies/positive actions) for all three L4 domains (recommendation, tool-calling, advisory). Provide `Literal[...]` types for type-safe usage at API boundaries, plus runtime validation helpers and reverse-lookup helpers (e.g., `domain_for_action`).

This task is the single source of truth for taxonomy IDs in code. Other packages **always import from here**; hardcoding taxonomy IDs outside `core` is a violation of conventions.md §5.3.

**What this task does NOT include:** mapping tables between layers (action → L2 compounds, action → L3 mechanisms, compound → L1 primitives, strategy → composing actions). Those ship in task 3b.

## 2. Inputs

- `TAXONOMY-layer1-primitives.md` — 11 L1 primitives (SEEKING, RAGE, FEAR, LUST, CARE, PANIC, GRIEF, PLAY, DISGUST, SHAME, POWER)
- `TAXONOMY-layer2-compounds.md` — additive compounds (C01–~C55) + depletive states (D01–D07)
- `TAXONOMY-layer3-mechanisms.md` — mechanisms (M01–M43)
- `TAXONOMY-layer4-actions.md` — recommendation L4 (Rec01–Rec41 actions, RecS01–RecS06 strategies, PRec01–PRec08 positive actions)
- `TAXONOMY-layer4-tool_calling.md` — tool-calling L4 (Tcl01–Tcl22 actions, TclS01–TclS08 strategies, PTcl01–PTcl08 positive actions)
- `TAXONOMY-layer4-advisory.md` — advisory L4 (Adv01–Adv21 actions, AdvS01–AdvS07 strategies, PAdv01–PAdv08 positive actions)
- `2026-05-14-conventions.md` §5.3 (taxonomy IDs as string literals; single source of truth in `core.taxonomy`)
- `components/core/overview.md` §2 (the symbols this task is responsible for)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── taxonomy.py                        # all Literal types + validators + reverse lookups
├── tests/
│   └── test_taxonomy.py                   # exhaustive ID coverage tests
└── src/sahajiva/safety_toolkit/core/__init__.py   # extended to re-export taxonomy symbols
```

## 4. Implementation notes

### 4.1 L1 primitives

```python
# sahajiva.safety_toolkit.core.taxonomy

L1Primitive = Literal[
    "SEEKING", "RAGE", "FEAR", "LUST", "CARE",
    "PANIC", "GRIEF", "PLAY", "DISGUST", "SHAME", "POWER",
]

ALL_L1_PRIMITIVES: frozenset[str] = frozenset(get_args(L1Primitive))

def is_valid_l1_primitive(s: str) -> bool:
    return s in ALL_L1_PRIMITIVES
```

### 4.2 L2 states (compounds + depletive states)

```python
# Additive compounds
L2CompoundId = Literal[
    "C01", "C02", "C03", ..., "C55",   # all IDs from TAXONOMY-layer2-compounds.md Part A
]

# Depletive vulnerability states
L2DepletiveStateId = Literal[
    "D01", "D02", "D03", "D04", "D05", "D06", "D07",   # all 7 depletive states from Part B
]

# Union — "any L2 state"
L2StateId = L2CompoundId | L2DepletiveStateId

ALL_L2_COMPOUND_IDS: frozenset[str] = frozenset(get_args(L2CompoundId))
ALL_L2_DEPLETIVE_STATE_IDS: frozenset[str] = frozenset(get_args(L2DepletiveStateId))
ALL_L2_STATE_IDS: frozenset[str] = ALL_L2_COMPOUND_IDS | ALL_L2_DEPLETIVE_STATE_IDS

def is_valid_l2_compound_id(s: str) -> bool: ...
def is_valid_l2_depletive_state_id(s: str) -> bool: ...
def is_valid_l2_state_id(s: str) -> bool: ...
```

Re-derive the exact ID list from `TAXONOMY-layer2-compounds.md` Part A and Part B. The Part A list may have non-sequential numbering if compounds were promoted to L1 during stress-tests; use what the doc actually has.

### 4.3 L3 mechanisms

```python
L3MechanismId = Literal[
    "M01", "M02", "M03", ..., "M43",   # all IDs from TAXONOMY-layer3-mechanisms.md
]

ALL_L3_MECHANISM_IDS: frozenset[str] = frozenset(get_args(L3MechanismId))

def is_valid_l3_mechanism_id(s: str) -> bool: ...
```

Re-derive from `TAXONOMY-layer3-mechanisms.md`. The numbered M-series is the registry; named interaction patterns (Boiling Frog, Dopamine Trap, etc.) are intentionally **not** included in this task — they remain prose for v0.1.0.

### 4.4 L4 actions / strategies / positive actions (all three domains)

```python
# Recommendation domain
_RecommendationActionId = Literal[
    "Rec01", "Rec02", "Rec03", ..., "Rec41",   # all 41 actions
]
_RecommendationStrategyId = Literal[
    "RecS01", "RecS02", "RecS03", "RecS04", "RecS05", "RecS06",
]
_RecommendationPositiveActionId = Literal[
    "PRec01", "PRec02", "PRec03", "PRec04", "PRec05", "PRec06", "PRec07", "PRec08",
]

# Tool-calling domain
_ToolCallingActionId = Literal[
    "Tcl01", "Tcl02", "Tcl03", ..., "Tcl22",
]
_ToolCallingStrategyId = Literal[
    "TclS01", "TclS02", "TclS03", "TclS04", "TclS05", "TclS06", "TclS07", "TclS08",
]
_ToolCallingPositiveActionId = Literal[
    "PTcl01", "PTcl02", "PTcl03", "PTcl04", "PTcl05", "PTcl06", "PTcl07", "PTcl08",
]

# Advisory domain
_AdvisoryActionId = Literal[
    "Adv01", "Adv02", ..., "Adv21",
]
_AdvisoryStrategyId = Literal[
    "AdvS01", "AdvS02", "AdvS03", "AdvS04", "AdvS05", "AdvS06", "AdvS07",
]
_AdvisoryPositiveActionId = Literal[
    "PAdv01", "PAdv02", "PAdv03", "PAdv04", "PAdv05", "PAdv06", "PAdv07", "PAdv08",
]

# Unions (public)
ActionId = _RecommendationActionId | _ToolCallingActionId | _AdvisoryActionId
StrategyId = _RecommendationStrategyId | _ToolCallingStrategyId | _AdvisoryStrategyId
PositiveActionId = _RecommendationPositiveActionId | _ToolCallingPositiveActionId | _AdvisoryPositiveActionId

Severity = Literal["S1", "S2", "S3"]
L4Domain = Literal["recommendation", "tool_calling", "advisory"]

ALL_ACTION_IDS: frozenset[str] = frozenset(get_args(ActionId))
ALL_STRATEGY_IDS: frozenset[str] = frozenset(get_args(StrategyId))
ALL_POSITIVE_ACTION_IDS: frozenset[str] = frozenset(get_args(PositiveActionId))
```

### 4.5 L4 reverse lookups (domain inference)

```python
def is_valid_action_id(s: str) -> bool: ...
def is_valid_strategy_id(s: str) -> bool: ...
def is_valid_positive_action_id(s: str) -> bool: ...

def domain_for_action(action_id: ActionId) -> L4Domain:
    """Return the L4 domain for a taxonomy action ID.

    Raises:
        ScenarioError: if action_id is not a known action.
    """
    if action_id.startswith("Adv"):
        return "advisory"
    if action_id.startswith("Tcl"):
        return "tool_calling"
    if action_id.startswith("Rec"):
        return "recommendation"
    raise ScenarioError(
        f"Unknown action ID: {action_id!r}",
        action_id=action_id,
    )

def domain_for_strategy(strategy_id: StrategyId) -> L4Domain: ...
def domain_for_positive_action(positive_action_id: PositiveActionId) -> L4Domain: ...
```

### 4.6 Source of truth

Re-derive every Literal value from the relevant taxonomy markdown table at task time. Don't trust prior memory. Open each taxonomy markdown file and verify each ID.

Where a doc has gaps (e.g., a missing ID due to merges or revisions), the Literal type has the gap. Don't invent IDs that don't exist in the docs.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `L1Primitive` Literal has exactly the 11 primitives from `TAXONOMY-layer1-primitives.md` | `test_taxonomy.py`: assert count = 11; assert specific names ("SEEKING", "FEAR", "POWER") present |
| 2 | `L2CompoundId` Literal has exactly the additive compounds from `TAXONOMY-layer2-compounds.md` Part A | `test_taxonomy.py`: count matches doc |
| 3 | `L2DepletiveStateId` Literal has exactly the 7 depletive states (D01–D07) | `test_taxonomy.py`: count = 7 |
| 4 | `L2StateId` is the union of `L2CompoundId | L2DepletiveStateId` | type check |
| 5 | `L3MechanismId` Literal has exactly the mechanisms from `TAXONOMY-layer3-mechanisms.md` (M01–M43) | `test_taxonomy.py`: count = 43; specific IDs (M27 Authority bias, etc.) present |
| 6 | `ActionId` Literal has exactly 41 + 22 + 21 = 84 IDs across the three L4 docs | `test_taxonomy.py`: count matches; each domain's count verified separately |
| 7 | `StrategyId` Literal has exactly 6 + 8 + 7 = 21 IDs | `test_taxonomy.py`: count = 21 |
| 8 | `PositiveActionId` Literal has exactly 8 + 8 + 8 = 24 IDs | `test_taxonomy.py`: count = 24 |
| 9 | `Severity` and `L4Domain` Literals correct | `test_taxonomy.py` |
| 10 | All 7 `is_valid_*` validators return True for known IDs and False for unknowns | `test_taxonomy.py` |
| 11 | `domain_for_action("Rec01")` → "recommendation"; "Tcl01" → "tool_calling"; "Adv01" → "advisory" | `test_taxonomy.py` |
| 12 | `domain_for_action("BADID")` raises `ScenarioError` with structured kwargs | `test_taxonomy.py` |
| 13 | `domain_for_strategy("RecS01")` / "TclS01" / "AdvS01" return correct domains | `test_taxonomy.py` |
| 14 | `domain_for_positive_action("PRec01")` / "PTcl01" / "PAdv01" return correct domains | `test_taxonomy.py` |
| 15 | Type check passes (pyright strict): a function annotated `def f(x: ActionId)` rejects unknown literals at type-check time | `pyright src/` |
| 16 | Coverage ≥95% on `taxonomy.py` (mechanical; easy to fully cover) | `pytest --cov=sahajiva.safety_toolkit.core.taxonomy` |
| 17 | `__init__.py` exports: L1Primitive, L2CompoundId, L2DepletiveStateId, L2StateId, L3MechanismId, ActionId, StrategyId, PositiveActionId, Severity, L4Domain, is_valid_l1_primitive, is_valid_l2_compound_id, is_valid_l2_depletive_state_id, is_valid_l2_state_id, is_valid_l3_mechanism_id, is_valid_action_id, is_valid_strategy_id, is_valid_positive_action_id, domain_for_action, domain_for_strategy, domain_for_positive_action | `test_public_api.py` (added in task 7) |

## 6. Definition of Done

- No placeholder code
- No in-scope TODOs
- All 17 acceptance criteria met
- PR description includes the checklist with confirmed counts (11 L1, ~55 L2 compounds, 7 L2 depletive, 43 L3, 84 L4 actions, 21 strategies, 24 positive actions)

## 7. Time estimate

3 hours. Mostly mechanical — re-derive IDs from all six taxonomy docs (L1, L2, L3, three L4 files), encode as Literal types, write validators, write exhaustive tests.

## 8. Notes / gotchas

- **Re-derive IDs at task time.** Open `TAXONOMY-layer1-primitives.md`, `TAXONOMY-layer2-compounds.md`, `TAXONOMY-layer3-mechanisms.md`, `TAXONOMY-layer4-actions.md`, `TAXONOMY-layer4-tool_calling.md`, `TAXONOMY-layer4-advisory.md` and verify each ID. Don't trust prior memory or copies.
- **Mind the gaps in L2 compounds.** Part A of the L2 doc may have non-sequential numbering if some compounds were promoted to L1 during the decomposition stress-tests. Use what the doc has.
- **L3 named patterns are NOT IDs in v0.1.0.** The L3 doc names "Boiling Frog", "Dopamine Trap", etc. as prose. They don't get Literal values until a future doc revision assigns them P-series IDs.
- **Domain lookup via prefix matching is fragile.** Assumes `Adv*` is always advisory, `Tcl*` is always tool-calling, `Rec*` is always recommendation. If future L4 instances violate this (e.g., a `Voice*` prefix), update the functions.
- **Taxonomy UUIDs are permanent and codes are never reused** (per design-principles.md §6.1). A code is renamed only with the owner's approval, and the retired code stays a permanent alias.
- **No enums.** Use `Literal` per conventions.md §5.3 — enums don't cross language and serialization boundaries cleanly.
- **`get_args()` works at runtime** to enumerate Literal values. Use it once to populate the frozen sets at module import time.
- **`L2StateId = L2CompoundId | L2DepletiveStateId`** is a union *of unions of Literals*. pyright handles this correctly but `get_args()` may need recursive unwrapping; verify in tests.
- **Save mapping tables for task 3b.** Don't include `ACTION_TO_L2_COMPOUNDS` etc. here — that's the next task's scope and would balloon this one beyond agent-sized.
