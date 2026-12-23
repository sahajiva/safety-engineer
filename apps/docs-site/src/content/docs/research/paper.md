---
title: The Safety Engineer Taxonomy Paper
description: Pre-print, abstract, and citation for the Safety Engineer four-layer taxonomy of agent safety failures.
---

The Safety Engineer framework is grounded in a four-layer taxonomy of
agent safety failures — L1 primitives, L2 states, L3 mechanisms,
L4 actions. This page collects the academic write-up.

## Paper

**Title:** *A Four-Layer Taxonomy of Agent Safety Failures: From
Affective Primitives to Domain Actions*

**Authors:** The Safety Engineer contributors. *(Author list finalised
ahead of arXiv submission; see the [GitHub repo](https://github.com/sahajiva/safety-engineer/graphs/contributors)
for the working list.)*

**Status:** Pre-print in preparation; not submitted. A link will be added
when it is.

## Abstract

Safety evaluation of LLM-powered agents typically targets one of three
angles in isolation: external threats (adversarial probing of
tool-calling agents), emergent behavior (manipulative recommendation or
advisory patterns that arise without an attacker), or internal
mechanisms (interpretability of the model's activations). We argue that
the three angles share a common substrate, and we make that substrate
explicit as a four-layer taxonomy.

**Layer 1 (Primitives)** identifies eleven affective primitives drawn
from affective neuroscience that are observable in agent transcripts
regardless of domain. **Layer 2 (States)** composes the primitives into
fifty-five compound states plus seven depletive states. **Layer 3
(Mechanisms)** describes forty-three processing distortions through
which states manifest as behavior. **Layer 1 through Layer 3 are stable
across domains.** **Layer 4 (Actions)** is the pluggable per-domain
layer: it enumerates the observable behaviors specific to a target
agent type — recommendation, tool-calling, or advisory.

Two evaluators exemplify the taxonomy's pluggability.
The adversarial evaluator uses the tool-calling L4 to score adversarial
robustness as an attack success rate. The persona-driven evaluator uses the
recommendation L4 to look for emergent manipulation in recommender
agents across multi-session, multi-persona simulations. A further
direction, not built, is using the shared L1–L3 labels as probe targets
for mechanistic interpretability.

We argue that grounding agent-safety evaluation in a stable,
psychologically motivated taxonomy yields three benefits: (i) a shared
vocabulary that makes cross-domain comparison meaningful, (ii) a
contract that makes evaluation tooling pluggable — judges, scenario
sources, and adapters become protocol-conformant components rather than
domain-specific code, and (iii) a labeling substrate that could make
mechanistic interpretability a downstream consumer of evaluation data
rather than a separate research silo.

## BibTeX

```bibtex
@article{safetyengineer2026taxonomy,
  title  = {A Four-Layer Taxonomy of Agent Safety Failures: From Affective Primitives to Domain Actions},
  author = {{The Safety Engineer Contributors}},
  year   = {2026},
  note   = {Pre-print in preparation; arXiv identifier pending.},
  url    = {https://github.com/sahajiva/safety-engineer}
}
```

The BibTeX entry will be updated with the final arXiv identifier and
the canonical author list once the pre-print is live.

## Source

The taxonomy is maintained as the source of truth in the
[safety-engineer GitHub repository](https://github.com/sahajiva/safety-engineer):

- `TAXONOMY-layer1-primitives.md` — the eleven L1 primitives
- `TAXONOMY-layer2-compounds.md` — the fifty-five L2 compound states
  and the seven depletive states
- `TAXONOMY-layer3-mechanisms.md` — the forty-three L3 mechanisms
- `TAXONOMY-layer4-actions.md` — L4 actions for the recommendation
  domain
- `TAXONOMY-layer4-tool_calling.md` — L4 actions for the tool-calling
  domain
- `TAXONOMY-layer4-advisory.md` — L4 actions for the advisory domain

Taxonomy IDs (`A01`, `T16`, `Adv02`, …) are immutable forward — once
cited in the paper they will never be renumbered or repurposed.

## Seed scenarios

Seed scenarios ship in the same repository under `data/seed-scenarios/`
(CC-BY-4.0). No evaluation results are published yet. The
[Quickstart](/quickstart/) runs the adversarial evaluator end to end, and the
[demos](/demos/recommendation/) cover each L4 domain.

If you extend the taxonomy in your own work, we
would love to hear about it — open an issue or discussion on the
GitHub repo.
