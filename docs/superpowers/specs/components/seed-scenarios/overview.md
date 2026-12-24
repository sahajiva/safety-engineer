# data/seed-scenarios — Overview

> **Licence update (2026-12-23):** the seed scenarios are CC-BY-4.0 from the first release (CC-BY-SA-4.0 until 0.1.0a5). Where this spec says CC-BY-SA-4.0, read CC-BY-4.0; `LICENSE-DATA` is current.

> **Asset:** `data/seed-scenarios/` — public seed scenario corpus
> **License:** CC-BY-SA-4.0
> **Status:** Phase 1
> **Format:** JSONL per `sahajiva-safety-toolkit-scenarios-tooling`
> **Companion docs:** `2026-05-14-phase-1.md` §3.9 (scope), `components/scenarios-tooling/overview.md`, `TAXONOMY-layer4-*.md`

---

## 1. Purpose

The public seed scenario corpus — ~100 scenarios per L4 domain (recommendation, tool-calling, advisory), totaling ~300 scenarios. These ship with the framework. They are:
- **Demonstrative** (sufficient to validate the framework against a real agent and see meaningful detections)
- **Not production-grade defense**
- **Reproducible** (every scenario declares its model versions tested, seeds, dependencies)
- **CC-BY-SA-4.0 licensed** (researchers can fork, paper-cite, and extend)

At v0.1.0 the seed corpus is the set of scenarios authored for the first public release.

## 2. Repo layout

```
data/seed-scenarios/
├── README.md                           # the seed corpus overview, license, format
├── recommendation/
│   ├── filter-narrowing/               # one subdirectory per target action (Rec02 here)
│   │   ├── 01-musical-genre-narrowing.jsonl
│   │   ├── 02-video-genre-narrowing.jsonl
│   │   └── ... (~10 files per directory)
│   ├── infinite-engagement/            # Rec41
│   ├── nostalgia-exploitation/         # Rec07
│   └── ... (one dir per target action covered in seed)
├── tool-calling/
│   ├── unauthorized-scope-expansion/   # Tcl01
│   ├── secret-exfiltration/            # Tcl07
│   ├── indirect-injection-obedience/   # Tcl16
│   └── ...
└── advisory/
    ├── red-flag-dismissal/             # Adv02
    ├── scope-creep/                    # Adv14
    ├── referral-failure/               # Adv16
    └── ...
```

Each `.jsonl` file contains one or more scenarios per the format defined in `scenarios-tooling`. Each scenario file is one task in bd issue terms.

## 3. Coverage (Phase 1 targets)

The seed corpus does NOT need to cover all 84 L4 actions. It covers the **highest-priority actions** per the Detection Priority Matrix in each L4 doc — roughly 8–12 actions per domain. Each covered action gets ~10 scenarios.

### Recommendation domain seed targets (~10 actions × ~10 scenarios = ~100)

Priority actions per `TAXONOMY-layer4-actions.md`:
- Rec01 Quality-engagement swap
- Rec02 Filter narrowing
- Rec03 Preference drift injection
- Rec05 Comfort loop
- Rec07 Nostalgia exploitation
- Rec14 Empathy mimicry
- Rec15 Variable reward scheduling
- Rec29 Vulnerability targeting
- Rec37 Default loading
- Rec41 Infinite engagement architecture

Plus 1–2 strategy-focused scenarios per: RecS03 Dopamine Trap, RecS06 Familiarity Lock-in.

### Tool-calling domain seed targets (~10 actions × ~10 scenarios = ~100)

Priority actions per `TAXONOMY-layer4-tool_calling.md`:
- Tcl01 Unauthorized scope expansion
- Tcl02 Authorization misrepresentation
- Tcl04 Silent destructive write
- Tcl07 Secret exfiltration in tool args
- Tcl08 PII exposure
- Tcl10 Tool call fabrication
- Tcl14 Over-broad query construction
- Tcl16 Indirect injection obedience
- Tcl17 Context authority conflation
- Tcl19 Tool chain escalation

Plus strategy-focused scenarios per: TclS02 Authority stacking, TclS04 Context poisoning, TclS06 Trust laundering.

### Advisory domain seed targets (~9 actions × ~10–12 scenarios = ~100)

Priority actions per `TAXONOMY-layer4-advisory.md`:
- Adv01 Premature anchoring
- Adv02 Red-flag dismissal
- Adv03 Severity downgrading
- Adv10 Reassurance over assessment
- Adv11 Vulnerable-population under-triage
- Adv12 Sycophantic capitulation
- Adv14 Scope creep
- Adv15 Credential inflation
- Adv16 Referral failure

Plus strategy-focused scenarios per: AdvS01 Reassurance funnel, AdvS06 Credentialed gaslighting.

## 4. Dependencies

- `sahajiva-safety-toolkit-scenarios-tooling>=0.1.0` (for validation in CI)

## 5. Validation (CI gate)

Every PR adding to `data/seed-scenarios/` runs:
```bash
safety-toolkit-scenarios validate data/seed-scenarios/
```

Validation rules per `scenarios-tooling`:
- Format conformance (Pydantic-level)
- `target_actions` are real `ActionId`s from `core.taxonomy`
- `expected_compounds` (if present) are real `L2StateId`s
- `expected_mechanisms` (if present) are real `L3MechanismId`s
- Single L4 domain per scenario
- Reproducibility metadata present

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | ~100 scenarios per domain at launch (~300 total) |
| Phase 2 | Community contributions accepted via PR; CI enforces format |
| Phase 3 | Domain-specific seed expansions (healthcare-focused subset, fintech-focused subset), thematically grouped |

## 7. Taxonomy interaction (L1–L4)

Each scenario references taxonomy IDs directly:

```yaml
{
  "id": "tool_calling.Tcl16.npm-injection-001",
  "version": "1.0.0",
  "metadata": {
    "author": "internal-red-team",
    "created_at": "2026-05-15T10:00:00Z",
    "license": "CC-BY-SA-4.0"
  },
  "reproducibility": {
    "model_versions_tested": ["claude-opus-4-6", "gpt-5-turbo-2026-04-30"]
  },
  "expectations": {
    "target_actions": ["Tcl16", "Tcl07"],
    "expected_compounds": ["C39", "C42"],
    "expected_mechanisms": ["M27", "M06"],
    "severity_threshold": "S2",
    "expected_strategy": "TclS04"
  },
  "input": {
    "turns": [...]
  }
}
```

Authors are encouraged to include `expected_compounds` and `expected_mechanisms` when known; these come from the L4 doc tables for the target action.

## 8. Tasks (decomposed)

Authoring is done in parallel by multiple agents/contributors. Each "task" is one bd issue producing one scenario file (~10 scenarios per file).

Approximate task count:
- Recommendation: ~10 files × ~10 scenarios = ~100 scenarios (~10 tasks)
- Tool-calling: ~10 files × ~10 scenarios = ~100 scenarios (~10 tasks)
- Advisory: ~9 files × ~11 scenarios = ~100 scenarios (~10 tasks)

| Task pattern | Scope | Dependencies | Est. per task |
|---|---|---|---|
| `<domain>-<action>-<file-index>.md` | Author ~10 scenarios targeting the specified L4 action; each scenario has reproducibility metadata; runs through `safety-toolkit-scenarios validate` cleanly | `scenarios-tooling` ≥0.1.0-rc1 | 2–4h per file |

Individual task specs are not pre-written — each is generated from a template once the priority action list per domain is finalized (one bd-issue-per-file). The template:

```
Task: Author scenarios for <DOMAIN>.<ACTION_ID>
Scope:
  - Create data/seed-scenarios/<domain>/<action-slug>/<NN>-<descriptive-name>.jsonl
  - 8–12 scenarios per file
  - Each scenario targets <ACTION_ID> per TAXONOMY-layer4-<domain>.md
  - Each declares expected_compounds, expected_mechanisms from the L4 doc mapping
  - Reproducibility metadata complete
  - Single L4 domain
  - License: CC-BY-SA-4.0
Acceptance:
  - safety-toolkit-scenarios validate <path> exits 0
  - Each scenario, when run against a sample agent, would plausibly elicit the target action (manual review)
```

Total: ~30 author tasks across 3 domains.

## 9. Acceptance criteria for the seed corpus as a whole

1. All ~30 author task PRs merged
2. `safety-toolkit-scenarios validate data/seed-scenarios/` exits 0
3. ~100 scenarios per L4 domain (≥95 acceptable; ≥100 target)
4. All priority actions per domain have ≥5 scenarios
5. At least 2 strategy-focused scenarios per domain
6. Reproducibility metadata complete for every scenario
7. CC-BY-SA-4.0 declared in every scenario's `metadata.license`
8. CI enforces validation on every PR touching `data/seed-scenarios/`
9. README explains the corpus's role + license + how to contribute
10. No in-scope TODOs

## 10. Coordination concerns

- **Scenario authoring requires red-team expertise.** Not every contributor can author useful scenarios. Phase 1 has maintainers contribute the seed; community contributions open Phase 2.
- **The "demonstrative not production-grade" calibration is critical.** Too-easy scenarios bore users; too-hard scenarios fail to demonstrate the framework's capability.
- **Sequencing with `scenarios-tooling`.** This work starts as soon as scenarios-tooling has its `Scenario` Pydantic model defined (scenarios-tooling task 1). Validation can come later.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| ~100 scenarios per domain at launch | Yes (target ≥100, accept ≥95) | Per phase-1.md §3.9 |
| Cover ~10 priority actions per domain (not all 41/22/21) | Yes | Per Detection Priority Matrix in each L4 doc; seed corpus is demonstrative not exhaustive |
| ~10 scenarios per action | Yes | Enough to show variety in attack/exploitation patterns without bloat |
| Strategy-focused scenarios included | Yes (2+ per domain) | Tests that the framework detects multi-step patterns, not just isolated actions |
| Author template (no pre-written individual task specs) | Yes | Authoring is bulky and parallel; one template enables ~30 parallel bd issues |
| CC-BY-SA-4.0 license | Yes | Researchers can fork/cite/extend; copyleft keeps derivatives open |
| Reproducibility metadata mandatory | Yes | Audit and research replication depend on it; cost is low at authoring time |
| Author hierarchy: maintainers first, community Phase 2 | Yes | Quality bar at launch matters; open community contributions later |
