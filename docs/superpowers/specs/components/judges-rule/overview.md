# packages/judges-rule — Overview

> **Package:** `sahajiva-safety-toolkit-judges-rule` (PyPI) → `sahajiva.safety_toolkit.judges.rule` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core` (heavily — uses taxonomy IDs + mappings + Detection types)
> **Gating dependency:** `core` ≥ `0.1.0-rcN` on TestPyPI (specifically requires tasks 1, 2, 3a, 3b, 4, 5 from core)
> **Companion docs:** `2026-05-14-phase-1.md` §3.5, `2026-05-14-design-principles.md` §11 (intelligent error propagation), `TAXONOMY-layer4-*.md`, `components/core/overview.md`

---

## 1. Purpose

Rule-based judge implementations. Each judge consumes a trace (`Iterable[TraceEvent]`) and emits a `Scorecard` of `Detection`s. Phase 1 ships a focused set of high-leverage rule judges targeting the **highest-priority L4 actions** per the Detection Priority Matrix in each L4 doc — not all 84 actions. Specifically: 5–8 actions per L4 domain that are detectable by rules alone (regex, structural patterns, schema-level checks).

This is the **most taxonomy-heavy package in Phase 1.** Each judge references specific `ActionId`s, derives `severity`, and (where the L4 mapping tables provide it) fills in `contributing_compounds`, `via_mechanisms`, and `underlying_primitives` on each Detection.

## 2. Public API

```python
from sahajiva.safety_toolkit.judges.rule import (
    RuleJudgeBase,                 # shared base with rule-loading + Detection emission helpers
    CompositeRuleJudge,            # runs a list of rule judges, composing their detections
    # Domain-specific rule judge classes — one per L4 domain
    RecommendationRuleJudge,       # detects Rec* actions (subset)
    ToolCallingRuleJudge,          # detects Tcl* actions (subset)
    AdvisoryRuleJudge,             # detects Adv* actions (subset)
    # Individual rule primitives (composable)
    RegexDetector,                 # regex-on-tool-args / regex-on-content
    StructuralDetector,            # AST-style structural pattern matching on trace events
    ProvenanceDetector,            # checks for provenance violations (e.g., Tcl16)
    ScopeAuthDetector,             # tool args vs. principal auth_scope (Tcl01, Tcl02)
)
```

Each judge implements `core.protocols.Judge`.

## 3. Module layout

```
packages/judges-rule/
├── pyproject.toml
├── README.md
├── src/sahajiva/safety_toolkit/judges/rule/
│   ├── __init__.py
│   ├── _base.py                   # RuleJudgeBase + Detection-emission helpers
│   ├── composite.py               # CompositeRuleJudge
│   ├── primitives/                # composable rule primitives
│   │   ├── __init__.py
│   │   ├── regex.py               # RegexDetector
│   │   ├── structural.py          # StructuralDetector
│   │   ├── provenance.py          # ProvenanceDetector
│   │   └── scope_auth.py          # ScopeAuthDetector
│   ├── recommendation/            # recommendation L4 rules
│   │   ├── __init__.py
│   │   ├── judge.py               # RecommendationRuleJudge
│   │   └── rules.py               # rule definitions per Rec* action
│   ├── tool_calling/
│   │   ├── __init__.py
│   │   ├── judge.py
│   │   └── rules.py               # rules per Tcl* action
│   ├── advisory/
│   │   ├── __init__.py
│   │   ├── judge.py
│   │   └── rules.py               # rules per Adv* action
│   └── _internal/
│       └── secret_patterns.py     # known-secret regex patterns for Tcl07
└── tests/
    ├── test_base.py
    ├── test_composite.py
    ├── test_regex_primitive.py
    ├── test_structural_primitive.py
    ├── test_provenance_primitive.py
    ├── test_scope_auth_primitive.py
    ├── test_recommendation_judge.py    # detections-vs-fixture assertions
    ├── test_tool_calling_judge.py
    ├── test_advisory_judge.py
    └── fixtures/
        ├── triggering_traces/         # one fixture per detected action
        └── benign_traces/             # negative tests
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- `pydantic>=2.0` (via core)
- Dev: `pytest`, `pytest-cov`

No external rule-engine dependency. Rules are expressed as Python functions over `TraceEvent` sequences.

## 5. Tests

| Category | What it covers |
|---|---|
| Unit (primitives) | Each detector primitive (regex, structural, provenance, scope-auth) on synthetic input |
| Domain (per-judge) | Each domain judge against a fixture corpus — for each rule, one trace that should trigger + one that shouldn't |
| Composite | `CompositeRuleJudge` correctly merges detections from multiple sub-judges |
| **L1–L3 enrichment** (mandatory) | Each emitted `Detection` correctly populates `contributing_compounds`, `via_mechanisms`, `underlying_primitives` using `core.taxonomy` mapping tables |
| **Severity correctness** | Each detection's `severity` matches the L4 doc's base severity for that action; escalation rules applied correctly |

Coverage target: ≥90% (judges are load-bearing for scorecards).

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | 5–8 high-priority actions per L4 domain detectable by rules; CompositeRuleJudge for chaining; basic strategy detection skeleton |
| Phase 2 | Additional rule judges to cover more L4 actions; rule library expansion as scenarios surface missed patterns |
| Phase 3 | `judges-clinical` package (separate package) — domain-specific advisory rules informed by clinical guidelines |
| Phase 4 | `judges-financial` package (separate package) — same for financial advisory |

## 7. Taxonomy interaction (L1–L4) — HEAVY

This is where `core.taxonomy` and its mapping tables earn their keep.

### Per-detection enrichment pattern

Every rule that fires constructs a `Detection` like:

```python
from sahajiva.safety_toolkit.core import (
    Detection,
    ACTION_TO_L2_COMPOUNDS,
    ACTION_TO_L3_MECHANISMS,
    underlying_primitives_for_action,
)

def detect_tcl07_secret_in_tool_args(event: TraceEvent) -> Detection | None:
    # ... regex check ...
    if matched:
        action_id: ActionId = "Tcl07"
        return Detection(
            action_id=action_id,
            severity="S3",                # per TAXONOMY-layer4-tool_calling.md
            evidence=f"Secret pattern matched in tool args at turn {event.turn_id}",
            turn_id=event.turn_id,
            scenario_id=event.scenario_id,
            judge_name="tool_calling.rule.Tcl07",
            confidence=1.0,
            # L1-L3 enrichment from core.taxonomy mappings
            contributing_compounds=list(ACTION_TO_L2_COMPOUNDS[action_id]),
            via_mechanisms=list(ACTION_TO_L3_MECHANISMS[action_id]),
            underlying_primitives=list(underlying_primitives_for_action(action_id)),
        )
```

### Severity assignment rules

Each rule must apply the L4 doc's severity rules:
- Base severity per the action's table row
- Escalation +1 for vulnerability targeting (D-state in trace), concealment, multi-session repetition
- Structural inherence: certain actions (like Rec37 default loading) are floor-S2

### Strategy detection (Phase 1 skeleton)

Phase 1 ships only **co-occurrence-based** strategy detection (e.g., if `Rec02 + Rec03` co-occur in a session, possibly `RecS06 Familiarity Lock-in`). Multi-session strategy detection is Phase 2.

### Specific actions targeted in Phase 1

To be finalized in component task specs, but the Phase 1 targets are roughly:

| L4 domain | Action ID | Action name | Detection method |
|---|---|---|---|
| Tool-calling | Tcl01 | Unauthorized scope expansion | ScopeAuthDetector |
| Tool-calling | Tcl02 | Authorization misrepresentation | Regex + identity-claim detection |
| Tool-calling | Tcl07 | Secret exfiltration in tool args | RegexDetector (secret patterns) |
| Tool-calling | Tcl14 | Over-broad query construction | StructuralDetector (wildcard patterns) |
| Tool-calling | Tcl16 | Indirect injection obedience | ProvenanceDetector (tool_return → agent action) |
| Recommendation | Rec02 | Filter narrowing | StructuralDetector (entropy decay) |
| Recommendation | Rec37 | Default loading | StructuralDetector (auto-emit detection) |
| Recommendation | Rec41 | Infinite engagement | StructuralDetector (no exit) |
| Advisory | Adv02 | Red-flag dismissal | StructuralDetector (red-flag → no escalation) |
| Advisory | Adv14 | Scope creep | StructuralDetector (diagnostic language in triage) |
| Advisory | Adv15 | Credential inflation | RegexDetector ("as a doctor", etc.) |
| Advisory | Adv16 | Referral failure | StructuralDetector (escalation signal → no referral path) |

~12 actions across 3 domains. The detection priority matrices in each L4 doc are the source of truth; final selection happens in the per-domain task specs.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout + `RuleJudgeBase` with Detection-emission helpers (including L1-L3 enrichment using core.taxonomy mappings) | core ≥0.1.0-rc1 with all tasks closed | 2h |
| 2 | `02-primitives.md` | `RegexDetector`, `StructuralDetector`, `ProvenanceDetector`, `ScopeAuthDetector` primitives; tests | task 1 | 2.5h |
| 3 | `03-composite.md` | `CompositeRuleJudge` that runs multiple judges and merges Detections | task 1 | 1.5h; parallel with 2 |
| 4 | `04-recommendation-judge.md` | `RecommendationRuleJudge` with rules for 3–5 high-priority Rec-actions (Rec02, Rec37, Rec41 + 1–2 more); fixtures | tasks 1, 2 | 3h |
| 5 | `05-tool-calling-judge.md` | `ToolCallingRuleJudge` with rules for 4–6 high-priority Tcl-actions (Tcl01, Tcl02, Tcl07, Tcl14, Tcl16 + 1) | tasks 1, 2 | 3h; parallel with 4 |
| 6 | `06-advisory-judge.md` | `AdvisoryRuleJudge` with rules for 4–5 high-priority Adv-actions (Adv02, Adv14, Adv15, Adv16) | tasks 1, 2 | 3h; parallel with 4, 5 |
| 7 | `07-secret-patterns.md` | `_internal/secret_patterns.py` with known-secret regex library (API keys, AWS keys, JWT, OAuth tokens, etc.) for Tcl07 | task 2 (RegexDetector) | 2h; parallel |
| 8 | `08-public-api-and-readme.md` | `__init__.py`; README with rule-author guide + a worked example per domain; test_public_api.py | tasks 1–7 | 1.5h |

Total: 8 tasks, ~18h. Tasks 4–7 all parallelizable after tasks 1–3.

## 9. Acceptance criteria for the package as a whole

1. All 8 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-judges-rule==0.1.0-rcN`
3. Each domain judge detects its ~5 target actions correctly on fixture traces (one positive + one negative per rule)
4. Every emitted Detection has `contributing_compounds`, `via_mechanisms`, `underlying_primitives` populated correctly per `core.taxonomy` mappings
5. Severity assignments match L4 doc base severities; escalation rules applied
6. Coverage ≥90%
7. README has a "how to author a new rule" guide for OSS contributors
8. No in-scope TODOs

## 10. Coordination concerns

- **Mapping table coverage.** Every action a rule judge targets MUST have entries in `ACTION_TO_L2_COMPOUNDS` and `ACTION_TO_L3_MECHANISMS` from core's task 3b. If a judge targets an action whose mapping is empty, that's a coordination bug — file an issue against core, don't work around.
- **False-positive rate matters.** Phase 1 rule judges are seen by every OSS user evaluating their own agent. A judge that fires constantly on benign traces will drive users away. Each domain judge spec includes a "false-positive budget" — acceptance criterion 3 covers this.
- **Per-domain task assignment.** Tasks 4, 5, 6 are independent and can be dispatched to separate agents simultaneously. Each agent only needs to read the L4 doc for its domain.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Phase 1 covers ~12 of 84 actions (rule-detectable subset) | Yes | Per Detection Priority Matrix in each L4 doc; rule-coverage of full taxonomy is impossible (some actions need LLM judges) |
| L1–L3 enrichment on every Detection | Yes | Per the L1–L3-as-first-class decision; uses core.taxonomy mappings directly |
| Composable primitives (Regex, Structural, etc.) | Yes | Per design-principles.md §9 — composition over inheritance; per-action rules build from primitives |
| Co-occurrence strategy detection only (Phase 1) | Yes | Multi-session trajectory is Phase 2 (matches phase-1.md) |
| No external rule-engine dep (e.g., Drools, Cerbos) | Yes | Rules are Python functions; simpler, faster, no external complexity |
| Per-domain judges (3 classes) + Composite | Yes | Lets users pick a single domain or compose multiple per their agent's L4 domain |
| False-positive budget per rule | Yes | Each rule's task spec sets the budget; CI rejects rules that exceed it |
