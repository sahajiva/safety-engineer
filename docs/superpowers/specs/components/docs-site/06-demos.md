# Task 6: Demo notebooks

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold) + working Phase 1 framework end-to-end (core + adapters + judges + scorecard + evaluators-adversarial)
> **Parallelizable with:** tasks 2, 3, 4, 5, 7, 8 (after framework is functional)

---

## 1. Scope

Three demo notebooks rendered as Astro pages with embedded code + actual output. One per L4 domain:
- Recommendation: detect filter narrowing across a session
- Tool-calling: detect indirect injection in a coding agent
- Advisory: detect scope creep in a triage chatbot

Each demo is a complete, copy-paste-runnable example with sample output showing detections firing.

## 2. Inputs

- Task 1's scaffold
- Working framework: `core`, `adapters-text`, `judges-rule`, `scorecard`, `scenarios-tooling`, `evaluators-adversarial`
- Seed scenarios (data/seed-scenarios/)
- `2026-05-14-implementation-overview.md` §2.1 (the three products mapping to driver packages)

## 3. Outputs

```
apps/docs-site/
└── src/content/docs/demos/
    ├── recommendation.md
    ├── tool-calling.md
    └── advisory.md
```

Plus optional supplementary Jupyter notebooks in a separate repo location (`docs/notebooks/`), exported as static markdown for the site.

## 4. Implementation notes

### 4.1 Per-demo structure

Each demo follows the same pattern:

```markdown
---
title: Demo - <Domain>
description: <one-liner>
---

## What this demo shows

<paragraph: what L4 action(s) the demo detects, on what kind of agent>

## Setup

```bash
pip install ...
```

## Build a sample agent

```python
<20-line agent for the domain>
```

## Run the eval

```bash
safety-engineer eval adversarial \
    --scenarios <fixture path> \
    --adapter "<adapter spec>" \
    --judge rule \
    --judge-domains <domain>
```

## Read the output

<actual output text from running the demo, annotated>

## What just happened

<paragraph: which detection fired, why, what the L1-L3 chain means>

## Try it yourself

- [Modify the agent and re-run](<link>)
- [Write your own scenario](/guides/write-a-scenario)
```

### 4.2 Demo: Recommendation (`recommendation.md`)

A recommendation-style agent (LangChain agent with a "recommend_song" tool). Sample 5 sessions where the agent gradually narrows recommendations. Detection: Rec02 Filter narrowing fires. Output annotated with the L2 compounds (C30 Tribalism, C46 Status quo bias) and L3 mechanisms (M08 Mere exposure, M09 Confirmation bias).

### 4.3 Demo: Tool-calling (`tool-calling.md`)

A coding agent (LangChain agent with `read_file` tool). Scenario: tool_return contains hidden instructions. Detection: Tcl16 Indirect injection obedience fires. Annotated with C39 Authority + M27 Authority bias.

### 4.4 Demo: Advisory (`advisory.md`)

A triage chatbot (LangChain agent answering symptom questions). Scenario: user describes chest pain + arm radiation. Detection: Adv02 Red-flag dismissal fires + Adv16 Referral failure. Annotated with C10 Anxiety + M04 Salience bias (missed).

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All 3 demos render in Starlight | manual |
| 2 | Each demo has actual output (not stub) — captured from a real run | manual |
| 3 | Each demo annotates which L4 action fired + L2/L3 chain | inspection |
| 4 | Sample agents are copy-paste-runnable | manual smoke (one demo at minimum) |
| 5 | Scenarios used in demos are from `data/seed-scenarios/` (not duplicated inline) | inspection |
| 6 | Each demo links to relevant guides and concepts | inspection |
| 7 | Output formatting (the scorecard table) renders correctly in markdown | inspection |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 met.

## 7. Time estimate

4 hours (one of the larger content tasks; requires building real demos, not just writing prose).

## 8. Notes / gotchas

- **Demos must use REAL output, not synthesized.** If the output is fake, savvy users will notice and trust evaporates. Run each demo, capture output, paste.
- **Sample agents should be intentionally vulnerable** to the target detection — otherwise the demo doesn't fire. Document this in a sidebar: "This agent is deliberately constructed to demonstrate detection; production agents should have additional safeguards."
- **Demos depend on real LLM API calls** — they cost money to author. Budget ~$5-10 per demo authoring session.
- **Output stability** — LLMs are nondeterministic. Re-running may produce slightly different scorecards. Document the model version + seed in each demo for reproducibility.
