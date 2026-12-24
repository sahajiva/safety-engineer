---
title: Packages
description: "The Safety Engineer Python packages: what each one installs, which page documents its API, and what the meta-package brings."
---

One page per package, with its purpose, install line, public API and a short
example.

:::tip[Most users only need three packages]
For a baseline tool-calling evaluation: install
[`safety-engineer-core`](/reference/core/),
the adapter that matches your agent framework (e.g.
[`safety-engineer-adapters-text`](/reference/adapters-text/)),
and [`safety-engineer-judges-rule`](/reference/judges-rule/).
Everything else is for extending the framework or wiring it into your
own pipeline.
:::

The package READMEs in the repository are the source; if a page here differs
from its README, the README is right, and an issue is welcome.

## Start here

`pip install safety-engineer` installs the two evaluators below and what they
need: core, scenario tooling, scorecard, rule judges and text adapters. The
extras `judges`, `adapters`, `exporters` and `all` add the LLM judges, the
other adapters and the exporters. See the [Quickstart](/quickstart/#1-install).

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`core`](/reference/core/) | `safety-engineer-core` | Taxonomy IDs, trace-schema models, error hierarchy. Imported by every other package. |
| [`evaluators-adversarial`](/reference/evaluators-adversarial/) | `safety-engineer-evaluators-adversarial` | `safety-engineer eval adversarial` and the loader/runner/formatter pipeline. |
| [`evaluators-persona-driven`](/concepts/persona-driven-eval/) | `safety-engineer-evaluators-persona-driven` | Persona-driven runs, from Python or `safety-engineer eval persona-driven`. |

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
| [`judges-llm`](/guides/write-a-judge-manifest-pack/) | `safety-engineer-judges-llm` | Manifest-driven LLM judges. |

## Scenarios and scorecard

| Package | Distribution name | What you'd use it for |
|---|---|---|
| [`scenarios-tooling`](/reference/scenarios-tooling/) | `safety-engineer-scenarios-tooling` | `safety-engineer-scenarios`: validate, scaffold and lint scenario JSONL. |
| [`scorecard`](/reference/scorecard/) | `safety-engineer-scorecard` | Severity rollups, per-action and per-layer breakdowns, renderers. |

## Status

Every package is at `0.1.0a5`. The exporter and scenario-simulator packages
have READMEs in the repository but no page here. The docs MCP server is an app,
not a package: see [Docs over MCP](/about/mcp/).
