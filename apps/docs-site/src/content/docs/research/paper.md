---
title: The Safety Engineer Taxonomy Paper
description: Pre-print, abstract, and citation for the Safety Engineer four-layer taxonomy of agent safety failures.
---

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

## Source

The taxonomy ships as registry data in `safety-engineer-core`; every ID is
listed under [Taxonomy IDs](/reference/taxonomy/). IDs (`A01`, `T16`, `Adv02`,
…) are never renumbered or repurposed, so citations stay valid.

## Seed scenarios

Seed scenarios are in the repository under `data/seed-scenarios/` (CC-BY-4.0).
No evaluation results are published yet. If you extend the taxonomy in your
own work, open an issue or discussion on the GitHub repository.
