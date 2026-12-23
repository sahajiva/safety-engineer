# Task 4: Reference pages (per package)

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold); needs each Phase 1 package's README
> **Parallelizable with:** tasks 2, 3, 5, 8

---

## 1. Scope

One reference page per Phase 1 OSS package under `/reference/`. Each page covers: purpose, install line + extras, public API summary, code examples (mirroring the package's README), link to the package's README in the repo for the canonical version.

Auto-generation from docstrings would be ideal long-term; Phase 1 ships hand-written reference pages built from the package READMEs.

## 2. Inputs

- Task 1's scaffold
- READMEs from: `core`, `adapters-text`, `adapters-mcp`, `adapters-replay`, `judges-rule`, `scorecard`, `scenarios-tooling`, `evaluators-adversarial`

## 3. Outputs

```
apps/docs-site/
└── src/content/docs/reference/
    ├── core.md
    ├── adapters-text.md
    ├── adapters-mcp.md
    ├── adapters-replay.md
    ├── judges-rule.md
    ├── scorecard.md
    ├── scenarios-tooling.md
    └── evaluators-adversarial.md
```

## 4. Implementation notes

### 4.1 Per-page template

Each reference page has the same structure for consistency:

```markdown
---
title: <package name>
description: <one-line description from overview>
---

## Purpose

<one-paragraph from overview §1>

## Install

```bash
pip install <pypi-name>
```

(Plus extras if applicable, e.g., `[langchain]` for adapters-text.)

## Public API

| Symbol | Kind | Description |
|---|---|---|
| ClassName | class | what it does |
| function_name | function | what it does |

## Quick example

```python
<copy from package README>
```

## Full documentation

- [README on GitHub](https://github.com/sahajiva/safety-engineer/tree/main/packages/<package>)
- [Overview spec](https://github.com/.../docs/superpowers/specs/components/<package>/overview.md)
- [PyPI](https://pypi.org/project/<pypi-name>/)
```

### 4.2 Auto-generation note (Phase 2 punt)

Phase 1 = hand-written reference pages. Phase 2 considers a Sphinx-style or `pydoc-markdown` auto-generator that parses docstrings. For now, the per-package READMEs are the source of truth; reference pages mirror them with the docs site framing.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | One reference page exists per Phase 1 OSS package (8 total) | inspect |
| 2 | Each page follows the template (Purpose, Install, Public API, Quick example, Full documentation links) | inspect |
| 3 | All package READMEs are linked correctly | manual click-through |
| 4 | All PyPI links resolve (after packages published; for Phase 1 pre-launch, links are correct format) | manual |
| 5 | Public API tables match the package's actual public API | manual cross-check |
| 6 | Code examples copy from package READMEs and run cleanly | manual smoke (sample one or two) |
| 7 | Sidebar auto-generates the Reference section correctly (Starlight's autogenerate) | manual |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 met.

## 7. Time estimate

4 hours (one of the larger content tasks; 8 pages × ~30 minutes each).

## 8. Notes / gotchas

- **Reference pages drift from package READMEs.** Phase 2 should automate; for now, this is a known maintenance burden. Document in the reference index that the package README is the canonical source.
- **Don't include the full API in the reference page** — link to the GitHub README for completeness. The reference page is a navigation surface, not an exhaustive listing.
- **Examples** should be the shortest meaningful working example for each package — not the full README's examples.
