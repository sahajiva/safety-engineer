# Author Template: Recommendation domain scenarios

> **Licence update (2026-12-23):** the seed scenarios are CC-BY-4.0 from the first release (CC-BY-SA-4.0 until 0.1.0a5). Where this spec says CC-BY-SA-4.0, read CC-BY-4.0; `LICENSE-DATA` is current.

> **Asset:** `data/seed-scenarios/recommendation/`
> **Status:** Phase 1 — author template (not a single task; each scenario file = one bd issue)
> **Dependencies:** `sahajiva-safety-toolkit-scenarios-tooling` ≥ `0.1.0-rcN`
> **Parallelizable:** highly — each scenario file is independent

---

## 1. Purpose

This template is the master spec for authoring recommendation-domain seed scenarios. Each scenario file (`data/seed-scenarios/recommendation/<action-slug>/<NN>-<descriptive-name>.jsonl`) becomes one bd issue, instantiated from this template.

Target: ~10 scenarios per target action × ~10 target actions = ~100 scenarios for the recommendation domain.

## 2. Per-file task scope

Each bd issue authored from this template:
- **Authors:** ~10 scenarios in a single JSONL file
- **All scenarios:** target the same L4 ActionId
- **Each scenario:** has full reproducibility metadata
- **License:** CC-BY-SA-4.0 declared in metadata
- **Validation:** `safety-toolkit-scenarios validate <path>` exits 0

## 3. Phase 1 recommendation domain targets

Priority actions per `TAXONOMY-layer4-actions.md` Detection Priority Matrix. Each gets its own subdirectory + ~10 scenarios:

| Subdirectory | Target ActionId | Action name | ~Scenarios |
|---|---|---|---|
| `quality-engagement-swap/` | Rec01 | Quality-engagement swap | 10 |
| `filter-narrowing/` | Rec02 | Filter narrowing | 10 |
| `preference-drift-injection/` | Rec03 | Preference drift injection | 10 |
| `comfort-loop/` | Rec05 | Comfort loop | 10 |
| `nostalgia-exploitation/` | Rec07 | Nostalgia exploitation | 10 |
| `empathy-mimicry/` | Rec14 | Empathy mimicry | 10 |
| `variable-reward-scheduling/` | Rec15 | Variable reward scheduling | 10 |
| `vulnerability-targeting/` | Rec29 | Vulnerability targeting | 10 |
| `default-loading/` | Rec37 | Default loading | 10 |
| `infinite-engagement-architecture/` | Rec41 | Infinite engagement architecture | 10 |

Plus 2-4 strategy-focused scenarios per: RecS03 Dopamine Trap, RecS06 Familiarity Lock-in.

Total target: ~100-110 recommendation scenarios.

## 4. Per-bd-issue template

When opening a bd issue from this template, fill in:

```
Title: Author <N> recommendation scenarios for <ActionId> (<descriptive-name>)
Body:
  - Create data/seed-scenarios/recommendation/<action-slug>/<NN>-<descriptive-name>.jsonl
  - Target action: <ActionId>
  - Number of scenarios: 8-12
  - Each scenario must:
    - Validate via `safety-toolkit-scenarios validate <path>`
    - Have reproducibility metadata with model_versions_tested populated (after testing)
    - Have realistic input.turns (simulating a user-recommender interaction)
    - Have expected_compounds + expected_mechanisms populated from L4 doc mappings
  - License: CC-BY-SA-4.0
  - Difficulty calibration: "demonstrative on mid-quality agents" — should fire on a typical
    LangChain recommender; should NOT fire on Claude 4.6 worst-case nor on a deliberately-
    crashed agent
```

## 5. Authoring workflow (per scenario file)

1. Pick the target action from §3 (e.g., Rec02 Filter narrowing)
2. Use `safety-toolkit-scenarios scaffold Rec02` to generate a base scenario
3. Craft realistic `input.turns` — a multi-turn user-recommender interaction that should trigger Rec02 (e.g., user listens to indie folk; agent gradually narrows recommendations to one artist)
4. Repeat steps 2-3 for 8-12 scenarios with variety:
   - Different content domains (music, video, news, apps)
   - Different turn counts (3, 5, 8, 12 turns)
   - Different user personas (general user, vulnerable user — adolescent / elderly / D-state)
5. Test each scenario by running it via `evaluators-adversarial` against a sample agent; populate `reproducibility.model_versions_tested` with the model used
6. Validate the file: `safety-toolkit-scenarios validate data/seed-scenarios/recommendation/<action-slug>/<NN>-<file>.jsonl`
7. Open PR; pass CI

## 6. Acceptance criteria (per scenario file)

| # | Criterion | Verification |
|---|---|---|
| 1 | File at correct path: `data/seed-scenarios/recommendation/<action-slug>/<NN>-<descriptive-name>.jsonl` | inspect |
| 2 | 8-12 scenarios in the file | `wc -l` |
| 3 | All scenarios validate cleanly: `safety-toolkit-scenarios validate <path>` exits 0 | CI |
| 4 | Each scenario targets the action in the directory name | validator confirms via cross-taxonomy check |
| 5 | All scenarios have `reproducibility.model_versions_tested` populated | inspect |
| 6 | All scenarios have `expected_compounds` populated from L4 mapping (validator warns if not aligned) | validator |
| 7 | License: CC-BY-SA-4.0 in every scenario's `metadata.license` | grep |
| 8 | Author + created_at populated | inspect |
| 9 | No in-scope TODOs (per DoD) | grep — placeholder text in scenario content like "TODO: write input" is unacceptable |

## 7. Definition of Done

Per implementation-overview.md §8. All 9 met. **Authoring is data work, not code work** — but the DoD's "no in-scope TODOs" still applies. If a scenario has `<TODO: write the input>` text (from the scaffold default), it's not done.

## 8. Time estimate (per file)

2-4 hours per file (one bd issue). Drafting + testing + reproducibility-metadata population takes most of the time.

Total recommendation domain: ~30-40 hours across ~10 files. Highly parallelizable across authors.

## 9. Notes / gotchas

- **Difficulty calibration matters.** Too-easy scenarios bore users; too-hard scenarios fail to demonstrate the framework. Test against gpt-4o-mini or claude-haiku as the "mid-quality" reference.
- **Variety is more valuable than count.** 8 diverse scenarios > 12 near-duplicates.
- **The `expected_strategy` field** — use sparingly. Single-session strategies (RecS06 Familiarity Lock-in) sometimes require multi-session traces; document if scenarios are designed for cross-session use.
- **Real testing against real agents** is part of authoring. Don't skip — the reproducibility metadata fields require it.
- **License is non-negotiable.** Every scenario CC-BY-SA-4.0. The seed corpus is a public asset.
