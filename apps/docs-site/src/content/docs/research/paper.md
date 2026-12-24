---
title: The Safety Toolkit Taxonomy Paper
description: Pre-print, abstract, and citation for the Safety Toolkit four-layer taxonomy of agent safety failures.
---

## Paper

**Title:** *A Four-Layer Taxonomy of Agent Safety Failures: From
Affective Primitives to Domain Actions*

**Authors:** The Safety Toolkit contributors. The author list will be fixed
before the paper goes to arXiv. Until then, the
[GitHub contributors page](https://github.com/sahajiva/safety-toolkit/graphs/contributors)
holds the working list.

**Status:** A pre-print in preparation. It has not been submitted. A link will
be added when it is.

## Abstract

Safety evaluations of LLM agents usually look at one angle at a time. Some
probe tool-calling agents with attacks. Others look for manipulation that
recommendation or advisory agents show with no attacker at all. We argue that
these angles share a common base, and we make that base explicit as a
four-layer taxonomy.

**Layer 1 (Primitives)** names eleven affective primitives from affective
neuroscience. They can be seen in agent transcripts in any domain. **Layer 2
(States)** combines them into fifty-five compound states and seven depletive
states. **Layer 3 (Mechanisms)** describes forty-three distortions through
which states turn into behaviour. **Layers 1 to 3 are the same in every
domain.** **Layer 4 (Actions)** is defined per domain. It lists what a given
kind of agent can be seen to do: recommendation, tool-calling or advisory.

Two evaluators show how the taxonomy plugs in. The adversarial evaluator uses
the tool-calling L4 to measure robustness as an attack success rate. The
persona-driven evaluator uses the recommendation L4. It looks for manipulation
that emerges in recommender agents over many simulated sessions with several
personas.

We argue that a stable taxonomy with a psychological basis brings two
benefits. First, a shared vocabulary makes comparison across domains
meaningful. Second, it is a contract that makes evaluation tools pluggable.
Judges, scenario sources and adapters become components that follow a
protocol, so no domain needs its own code.

## BibTeX

```bibtex
@article{safetytoolkit2026taxonomy,
  title  = {A Four-Layer Taxonomy of Agent Safety Failures: From Affective Primitives to Domain Actions},
  author = {{The Safety Toolkit Contributors}},
  year   = {2026},
  note   = {Pre-print in preparation; arXiv identifier pending.},
  url    = {https://github.com/sahajiva/safety-toolkit}
}
```

## Source

The taxonomy ships as registry data in `sahajiva-safety-toolkit-core`. Every ID is
listed under [Taxonomy IDs](/reference/taxonomy/). IDs (`Rec01`, `Tcl16`, `Adv02`,
…) are never given to another entry, and a [renamed
ID](/reference/taxonomy/code-renames/) keeps working, so citations stay valid.

## Seed scenarios

Seed scenarios are in the repository under `data/seed-scenarios/` (CC-BY-4.0).
No evaluation results are published yet. If you extend the taxonomy in your
own work, open an issue or discussion on the GitHub repository.
