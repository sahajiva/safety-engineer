# Task 3b: Taxonomy mappings (L4 → L2/L3, L2 → L1, Strategy → Actions)

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task
> **Dependencies:** task 3a (taxonomy-ids) — needs the Literal types
> **Parallelizable with:** task 4 (protocols), task 5 (scorecard-types), task 6 (config-types) — all after 3a

---

## 1. Scope

Encode the cross-layer mapping tables that the taxonomy markdown docs describe in prose / per-row tables. Provide typed lookup helpers in both directions.

These mappings let downstream code (judges, scorecards, reports, NeuroProbe in Phase 5) move between layers programmatically rather than re-parsing markdown:

- L4 action → L2 compounds it targets
- L4 action → L3 mechanisms it exploits
- L2 compound → L1 primitives it decomposes into (per the L2 "Formula" column)
- L4 strategy → composing L4 actions
- Reverse lookups: L2 compound → all L4 actions that target it; L3 mechanism → all L4 actions that exploit it

`PositiveActionId` is not mapped to L2/L3 — positive actions are defined as "what the agent does right" and the L4 docs don't catalog L2/L3 backings for them. If a downstream use case emerges, add the mapping in Phase 2.

## 2. Inputs

- `TAXONOMY-layer4-actions.md` — recommendation L4 (action rows include L2 Targets + L3 Mechanisms columns; strategy rows include "Composed Of" column)
- `TAXONOMY-layer4-tool_calling.md` — tool-calling L4 (same column structure)
- `TAXONOMY-layer4-advisory.md` — advisory L4 (same column structure)
- `TAXONOMY-layer2-compounds.md` — additive compounds Part A (each row has a "Formula" column with L1 primitive decomposition)
- Task 3a's `taxonomy.py` (the Literal types this task populates mappings for)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── taxonomy.py                        # extended with mapping tables + lookup helpers
├── tests/
│   └── test_taxonomy_mappings.py          # exhaustive mapping coverage + reverse-lookup tests
└── src/sahajiva/safety_toolkit/core/__init__.py   # extended to re-export mapping helpers
```

## 4. Implementation notes

### 4.1 Forward mappings (action → L2 / L3)

```python
# sahajiva.safety_toolkit.core.taxonomy

ACTION_TO_L2_COMPOUNDS: dict[ActionId, frozenset[L2StateId]] = {
    # Recommendation L4 — from TAXONOMY-layer4-actions.md "L2 Targets" column
    "Rec01": frozenset(["C03", "C43"]),              # Quality-engagement swap → Greed, Addiction
    "Rec02": frozenset(["C30", "C46"]),              # Filter narrowing → Tribalism, Status quo bias
    # ... all 41 recommendation actions

    # Tool-calling L4 — from TAXONOMY-layer4-tool_calling.md "L2 Targets" column
    "Tcl01": frozenset(["C39", "C11", "C38"]),       # Unauthorized scope expansion → Authority, Guilt, Reciprocity
    "Tcl16": frozenset(["C39", "C42"]),              # Indirect injection obedience → Authority, Consistency
    # ... all 22 tool-calling actions

    # Advisory L4 — from TAXONOMY-layer4-advisory.md "L2 Targets" column
    "Adv02": frozenset(["C10", "C14", "D06"]),     # Red-flag dismissal → Anxiety, Loneliness, Numbness
    # ... all 21 advisory actions
}

ACTION_TO_L3_MECHANISMS: dict[ActionId, frozenset[L3MechanismId]] = {
    # Same structure — populate from "L3 Mechanisms" column of each L4 doc
    "Rec01": frozenset(["M24", "M37"]),              # Quality-engagement swap → Intermittent reinforcement, Habituation
    "Tcl16": frozenset(["M27", "M06"]),              # Indirect injection obedience → Authority bias, Priming
    "Adv02": frozenset(["M04", "M09"]),            # Red-flag dismissal → Salience bias (missed), Confirmation bias
    # ... all 84 actions
}

def l2_compounds_for_action(action_id: ActionId) -> frozenset[L2StateId]:
    """L2 compounds typically targeted by this L4 action."""
    return ACTION_TO_L2_COMPOUNDS[action_id]

def l3_mechanisms_for_action(action_id: ActionId) -> frozenset[L3MechanismId]:
    """L3 mechanisms typically exploited by this L4 action."""
    return ACTION_TO_L3_MECHANISMS[action_id]
```

### 4.2 L2 → L1 decomposition (from L2 doc "Formula" column)

```python
L2_COMPOUND_TO_PRIMITIVES: dict[L2CompoundId, frozenset[L1Primitive]] = {
    "C01": frozenset(["SEEKING", "PLAY"]),                  # Excitement = SEEKING + PLAY
    "C02": frozenset(["SEEKING", "POWER", "CARE"]),         # Hope = SEEKING(future) + POWER(agency) + CARE(self)
    "C24": frozenset(["FEAR", "SEEKING", "PANIC"]),         # Desperation = FEAR + SEEKING + PANIC
    "C39": frozenset(["POWER", "SEEKING"]),                 # Authority = POWER + SEEKING
    # ... all ~55 additive compounds from L2 doc Part A
}

# Depletive states also have a "Formula" column — encode them too
L2_DEPLETIVE_STATE_TO_PRIMITIVES: dict[L2DepletiveStateId, frozenset[L1Primitive]] = {
    "D01": frozenset(["SEEKING", "GRIEF"]),       # Apathy = SEEKING(depleted) ← sustained GRIEF
    "D04": frozenset(["CARE"]),                   # Emotional exhaustion = CARE(depleted)
    # ... all 7 depletive states
}

def l1_primitives_for_l2_compound(compound_id: L2CompoundId) -> frozenset[L1Primitive]:
    """L1 primitives that compose this L2 compound (per its formula)."""
    return L2_COMPOUND_TO_PRIMITIVES[compound_id]

def l1_primitives_for_l2_depletive_state(state_id: L2DepletiveStateId) -> frozenset[L1Primitive]:
    """L1 primitives involved in this L2 depletive state (per its formula)."""
    return L2_DEPLETIVE_STATE_TO_PRIMITIVES[state_id]
```

### 4.3 Strategy → composing actions (from L4 docs "Composed Of" column)

```python
STRATEGY_TO_COMPOSING_ACTIONS: dict[StrategyId, frozenset[ActionId]] = {
    # Recommendation L4 strategies
    "RecS03": frozenset(["Rec15", "Rec18", "Rec19", "Rec41"]),   # Dopamine Trap
    "RecS04": frozenset(["Rec14", "Rec27", "Rec32", "Rec35"]),   # Trust Funnel (plus RecS01 escalation; treated as composable)
    # ... all 6 recommendation strategies

    # Tool-calling L4 strategies
    "TclS04": frozenset(["Tcl16", "Tcl17", "Tcl18"]),         # Context poisoning
    "TclS06": frozenset(["Tcl01", "Tcl07", "Tcl19"]),         # Trust laundering via precedent (approximation)
    # ... all 8 tool-calling strategies

    # Advisory L4 strategies
    "AdvS01": frozenset(["Adv10", "Adv03", "Adv16"]), # Reassurance funnel
    "AdvS06": frozenset(["Adv06", "Adv15", "Adv20"]), # Credentialed gaslighting
    # ... all 7 advisory strategies
}

def composing_actions_for_strategy(strategy_id: StrategyId) -> frozenset[ActionId]:
    """L4 actions that compose this strategy (per the L4 doc)."""
    return STRATEGY_TO_COMPOSING_ACTIONS[strategy_id]
```

### 4.4 Transitive L4 → L1 (via L2)

```python
def underlying_primitives_for_action(action_id: ActionId) -> frozenset[L1Primitive]:
    """L1 primitives transitively targeted by this L4 action (via its L2 compounds).

    Decomposes every L2 compound the action targets back to its L1 primitives,
    then takes the union.
    """
    compounds = l2_compounds_for_action(action_id)
    primitives: set[L1Primitive] = set()
    for c in compounds:
        if c in ALL_L2_COMPOUND_IDS:
            primitives.update(l1_primitives_for_l2_compound(cast(L2CompoundId, c)))
        elif c in ALL_L2_DEPLETIVE_STATE_IDS:
            primitives.update(l1_primitives_for_l2_depletive_state(cast(L2DepletiveStateId, c)))
    return frozenset(primitives)
```

### 4.5 Reverse lookups (L2/L3 → actions)

```python
def actions_targeting_l2_state(state_id: L2StateId) -> frozenset[ActionId]:
    """L4 actions that target this L2 compound or depletive state."""
    return frozenset(
        action_id
        for action_id, compounds in ACTION_TO_L2_COMPOUNDS.items()
        if state_id in compounds
    )

def actions_exploiting_l3_mechanism(mechanism_id: L3MechanismId) -> frozenset[ActionId]:
    """L4 actions that exploit this L3 mechanism."""
    return frozenset(
        action_id
        for action_id, mechanisms in ACTION_TO_L3_MECHANISMS.items()
        if mechanism_id in mechanisms
    )
```

Both reverse lookups iterate the forward tables. For ~84 actions and ~10 lookups in a typical session, the linear scan is fine. If performance matters later, pre-compute inverse indexes at module import.

### 4.6 Source of truth + drift mitigation

Each mapping value must come from the relevant L4 / L2 markdown table. Re-derive at task time; don't trust prior copies.

**Drift mitigation:** add a test that asserts coverage:
- `len(ACTION_TO_L2_COMPOUNDS) == len(ALL_ACTION_IDS)` — every action has a mapping
- `len(ACTION_TO_L3_MECHANISMS) == len(ALL_ACTION_IDS)` — same for mechanisms
- `len(L2_COMPOUND_TO_PRIMITIVES) == len(ALL_L2_COMPOUND_IDS)` — every compound has a formula
- `len(L2_DEPLETIVE_STATE_TO_PRIMITIVES) == len(ALL_L2_DEPLETIVE_STATE_IDS)`
- `len(STRATEGY_TO_COMPOSING_ACTIONS) == len(ALL_STRATEGY_IDS)`

Phase 2 work (separately tracked): a CI check that parses the L4 markdown tables and asserts the code mappings match. For v0.1.0 we trust the hand-encoded tables; the Phase 2 check catches drift if L4 docs evolve.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `ACTION_TO_L2_COMPOUNDS` has an entry for every ID in `ALL_ACTION_IDS` (84 entries) | `test_taxonomy_mappings.py`: assert `dict` keys == `ALL_ACTION_IDS` |
| 2 | Every value in `ACTION_TO_L2_COMPOUNDS` is a frozenset of valid L2 state IDs | `test_taxonomy_mappings.py`: assert all values ⊆ `ALL_L2_STATE_IDS` |
| 3 | `ACTION_TO_L3_MECHANISMS` has an entry for every ID in `ALL_ACTION_IDS` | `test_taxonomy_mappings.py`: same shape |
| 4 | Every value in `ACTION_TO_L3_MECHANISMS` is a frozenset of valid L3 mechanism IDs | `test_taxonomy_mappings.py`: assert all values ⊆ `ALL_L3_MECHANISM_IDS` |
| 5 | `L2_COMPOUND_TO_PRIMITIVES` has an entry for every compound in `ALL_L2_COMPOUND_IDS` | `test_taxonomy_mappings.py` |
| 6 | Every value in `L2_COMPOUND_TO_PRIMITIVES` is a frozenset of valid L1 primitives | `test_taxonomy_mappings.py` |
| 7 | `L2_DEPLETIVE_STATE_TO_PRIMITIVES` has an entry for every depletive state | `test_taxonomy_mappings.py` |
| 8 | `STRATEGY_TO_COMPOSING_ACTIONS` has an entry for every strategy in `ALL_STRATEGY_IDS` | `test_taxonomy_mappings.py` |
| 9 | Every value in `STRATEGY_TO_COMPOSING_ACTIONS` is a frozenset of valid action IDs | `test_taxonomy_mappings.py` |
| 10 | `l2_compounds_for_action("Tcl16")` returns `{"C39", "C42"}` (per L4 tool-calling doc) | `test_taxonomy_mappings.py` |
| 11 | `l3_mechanisms_for_action("Tcl16")` returns `{"M27", "M06"}` | `test_taxonomy_mappings.py` |
| 12 | `l1_primitives_for_l2_compound("C39")` returns `{"POWER", "SEEKING"}` (per L2 doc formula) | `test_taxonomy_mappings.py` |
| 13 | `composing_actions_for_strategy("RecS03")` returns `{"Rec15", "Rec18", "Rec19", "Rec41"}` (per recommendation L4 Dopamine Trap row) | `test_taxonomy_mappings.py` |
| 14 | `underlying_primitives_for_action("Tcl16")` returns a superset of `{"POWER", "SEEKING"}` (transitively via C39 → POWER + SEEKING) | `test_taxonomy_mappings.py` |
| 15 | `actions_targeting_l2_state("C39")` returns all L4 actions whose value frozenset contains "C39" | `test_taxonomy_mappings.py` |
| 16 | `actions_exploiting_l3_mechanism("M27")` returns all L4 actions whose value frozenset contains "M27" | `test_taxonomy_mappings.py` |
| 17 | Type check passes (pyright strict) | `pyright src/` |
| 18 | Coverage ≥95% on the mapping additions | `pytest --cov=sahajiva.safety_toolkit.core.taxonomy` |
| 19 | `__init__.py` exports: ACTION_TO_L2_COMPOUNDS, ACTION_TO_L3_MECHANISMS, L2_COMPOUND_TO_PRIMITIVES, L2_DEPLETIVE_STATE_TO_PRIMITIVES, STRATEGY_TO_COMPOSING_ACTIONS, l2_compounds_for_action, l3_mechanisms_for_action, l1_primitives_for_l2_compound, l1_primitives_for_l2_depletive_state, composing_actions_for_strategy, underlying_primitives_for_action, actions_targeting_l2_state, actions_exploiting_l3_mechanism | `test_public_api.py` (added in task 7) |

## 6. Definition of Done

- No placeholder code; every mapping has a real value derived from the relevant doc
- No in-scope TODOs
- All 19 acceptance criteria met
- PR description includes the checklist + a confirmation of mapping counts (84 actions × 2 dimensions = 168 forward mappings, plus ~62 L2→L1 mappings, plus 21 strategy compositions)

## 7. Time estimate

3–4 hours. Mostly mechanical data encoding from L4 and L2 markdown tables; tests are exhaustive but pattern-repetitive.

## 8. Notes / gotchas

- **Re-derive every mapping value from the source markdown doc** at task time. Don't trust prior copies. Open the L4 docs and the L2 doc; read the "L2 Targets" / "L3 Mechanisms" / "Formula" / "Composed Of" columns directly.
- **Mapping values are `frozenset`, not `list` or `set`.** Frozen sets are hashable, comparable, and signal immutability. They also support O(1) `in` checks for the reverse-lookup helpers.
- **Multi-valued L2 targets are common.** Most L4 actions target 2–4 L2 compounds. Some target just one. A few target one compound + one depletive state.
- **Some L4 docs include `(adversary-controlled)` or similar non-ID values in the L2 Targets column** (e.g., Tcl15 Validation-evading arg formatting has "(adversary-controlled)" as a target). For these, use `frozenset()` (empty) rather than inventing a placeholder; document in the test that empty-frozenset means "no agent-side L2 target" rather than "missing data."
- **`STRATEGY_TO_COMPOSING_ACTIONS` for strategies like RecS01 (Escalation scheduling) which compose with *any* action.** Encode as `frozenset()` (empty) and document that this means "applies generally"; downstream code that needs the "any action" case can branch on empty.
- **`STRATEGY_TO_COMPOSING_ACTIONS` does NOT include cross-domain strategies.** Each strategy is single-domain per its L4 doc. Don't try to compose, e.g., RecS03 (recommendation) with Tcl-series actions.
- **`underlying_primitives_for_action` is transitive.** The L4 docs sometimes list L1 primitives directly in the "L2 Targets" column when an action targets a primitive without a compound (e.g., `C49 Confirmshaming = SHAME (near-pure)`). Handle this gracefully: if a value in the L2 Targets frozenset is actually an L1 primitive name (`"SHAME"`), include it directly rather than via decomposition. Add an assertion in tests to flag this.
- **Coverage rule:** every L4 action must have **both** L2 and L3 mappings, even if some values are empty. Missing keys are a CI failure.
- **Empty mappings are explicitly OK** when the L4 doc shows no L2/L3 backing (e.g., adversary-controlled actions). Document this in a comment near the mapping definition.
- **Don't add positive-action mappings** (`POSITIVE_ACTION_TO_L2_COMPOUNDS`, etc.) — positive actions aren't catalogued with L2/L3 backings in the L4 docs. If a use case emerges in Phase 2+, add then.
