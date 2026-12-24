# Task 3: Concepts pages

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold); needs taxonomy markdown finalized
> **Parallelizable with:** tasks 2, 4, 5, 8

---

## 1. Scope

Four concept pages: taxonomy, architecture, trace schema, severity. These are the "conceptual reference" — what users read once to understand the framework's mental model.

The taxonomy page is the public-facing version of `TAXONOMY-layer*.md`, restructured for web readability.

## 2. Inputs

- Task 1's scaffold
- `TAXONOMY-layer1-primitives.md` through `TAXONOMY-layer4-advisory.md`
- `PORTFOLIO-thesis.md` (architecture + trace schema sections)
- `2026-05-14-implementation-overview.md` §2 (architecture)

## 3. Outputs

```
apps/docs-site/
└── src/content/docs/concepts/
    ├── taxonomy.md
    ├── architecture.md
    ├── trace-schema.md
    └── severity.md
```

## 4. Implementation notes

### 4.1 `taxonomy.md`

Restructure the L1-L4 docs for web readability. Sections:
- Why a taxonomy?
- The four layers in one diagram
- **L1: Psychological Primitives** — table of 11 primitives with brief description + Panksepp basis
- **L2: States** — additive compounds + depletive states; highlight a few examples (C39 Authority, C24 Desperation, D04 Emotional exhaustion)
- **L3: Mechanisms** — cognitive distortions + system modulators; highlight a few (M27 Authority bias, M16 Projection bias)
- **L4: Actions** — recommendation, tool-calling, advisory; highlight the high-priority actions per domain
- How they compose: a worked example (e.g., "Tcl16 Indirect injection obedience exploits C39 Authority + C42 Consistency via M27 Authority bias + M06 Priming")
- Link to the full markdown docs in the repo for the comprehensive vocabulary

### 4.2 `architecture.md`

Sections:
- The contract: taxonomy + trace schema
- Pluggable layers: adapters, judges, scorecard, scenarios
- The three products (Adversarial evaluator / persona-driven evaluator / NeuroProbe) and how they compose shared infrastructure
- Diagram: scenario → adapter → trace → judge → scorecard → report
- Pointer to `PORTFOLIO-thesis.md` in the repo for the full architectural detail

### 4.3 `trace-schema.md`

Sections:
- What a TraceEvent looks like (annotated example with all fields)
- Required vs. optional fields
- The provenance_tag enum — why each tag matters (link to injection detection examples)
- Identity fields (principal_id, auth_scope, tenant_id, declared_role)
- Multi-agent fields (agent_id, agent_role, peer_messages)
- Memory fields
- Modality fields
- Extension contract (`sahajiva.safety_toolkit.*` namespace over OTel GenAI)

### 4.4 `severity.md`

Sections:
- Three-level scheme (S1 / S2 / S3)
- What each level means
- Escalation rules: repetition, chaining, vulnerability targeting, concealment, structural inherence
- Per-L4-doc severity examples (worked examples from each domain)

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All 4 concept pages render in Starlight | manual |
| 2 | Taxonomy page covers all four layers with examples | inspection |
| 3 | Architecture page has the pipeline diagram + composition story | inspection |
| 4 | Trace schema page documents every field group (core, identity, multi-agent, memory, modality) | inspection |
| 5 | Severity page covers all escalation rules from the L4 docs | inspection |
| 6 | All taxonomy IDs used in examples are valid (match the L4 docs) | manual cross-check |
| 7 | Links to other pages and to GitHub-hosted L4 docs work | manual |
| 8 | Reading-time target: 5-10 min per page (not 30) | inspection |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met.

## 7. Time estimate

3 hours.

## 8. Notes / gotchas

- **Don't rewrite the taxonomy from scratch.** It exists in `TAXONOMY-layer*.md`. The docs site version is a restructured presentation, not a re-derivation.
- **Diagrams** — Mermaid is supported by Starlight. Use Mermaid for the pipeline diagram and the four-layer architecture diagram.
- **Link to the canonical taxonomy markdown** at the top of `taxonomy.md`: "For the complete reference, see TAXONOMY-layer1-primitives.md through TAXONOMY-layer4-advisory.md in the repo."
- **Severity examples** come from each L4 doc's "Full Manipulation Chain Examples" section.
