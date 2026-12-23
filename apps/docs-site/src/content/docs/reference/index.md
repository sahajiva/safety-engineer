---
title: Reference
description: Per-package API reference for the Safety Engineer framework.
sidebar:
  order: 0
---

API reference for packages in the Safety Engineer framework, one
page for most packages. Each page covers the package's purpose, install line,
public API surface, and the shortest meaningful example.

:::tip[Most users only need three packages]
For a baseline tool-calling evaluation: install
[`safety-engineer-core`](/reference/core/),
the adapter that matches your agent framework (e.g.
[`safety-engineer-adapters-text`](/reference/adapters-text/)),
and [`safety-engineer-judges-rule`](/reference/judges-rule/).
Everything else is for extending the framework or wiring it into your
own pipeline.
:::

The pages are hand-written. The package README in the repo is the
canonical source of truth — reference pages mirror the README with
docs-site framing. If a page drifts from its README, the README wins;
file an issue.

## Start here

Nothing is on PyPI yet; install from source as in the
[Quickstart](/quickstart/#1-install). After release, `pip install safety-engineer`
installs the two evaluators below and what they need (core, scenario tooling,
scorecard, rule judges, text adapters). The extras `judges`, `adapters`,
`exporters` and `all` add the LLM judges, the other adapters and the exporters.

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`core`](/reference/core/) | `safety-engineer-core` | Taxonomy IDs, trace-schema models, error hierarchy. Imported by every other package. |
| [`evaluators-adversarial`](/reference/evaluators-adversarial/) | `safety-engineer-evaluators-adversarial` | `safety-engineer eval adversarial` and the loader/runner/formatter pipeline. |
| [`evaluators-persona-driven`](/reference/evaluators-persona-driven/) | `safety-engineer-evaluators-persona-driven` | Persona-driven runs, from Python or `safety-engineer eval persona-driven`. |

## Adapters

Adapters turn framework calls into the standard trace schema.

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`adapters-text`](/reference/adapters-text/) | `safety-engineer-adapters-text` | LangChain, OpenAI Agents SDK and Claude Agent SDK. |
| [`adapters-mcp`](/reference/adapters-mcp/) | `safety-engineer-adapters-mcp` | An MCP server that records tool calls. |
| [`adapters-replay`](/reference/adapters-replay/) | `safety-engineer-adapters-replay` | Pre-recorded LangSmith, Langfuse, Phoenix and OTel traces. |

## Judges

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`judges-rule`](/reference/judges-rule/) | `safety-engineer-judges-rule` | Deterministic pattern judges. No LLM cost; the default. |
| [`judges-llm`](https://github.com/sahajiva/safety-engineer/blob/main/packages/judges-llm) | `safety-engineer-judges-llm` | Manifest-driven LLM judges. |

## Scenarios and scorecard

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`scenarios-tooling`](/reference/scenarios-tooling/) | `safety-engineer-scenarios-tooling` | `safety-engineer-scenarios`: validate, scaffold and lint scenario JSONL. |
| [`scorecard`](/reference/scorecard/) | `safety-engineer-scorecard` | Severity rollups, per-action and per-layer breakdowns, renderers. |

## Docs and tooling

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`docs-mcp`](/reference/docs-mcp/) | n/a (app, not deployed) | MCP server for these docs, run locally. |

## Status

Every package is alpha (`0.1.0a5`) and none is published yet. The
exporter and scenario-simulator packages have READMEs in the repository
but no reference page.
