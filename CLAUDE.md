# Safety Toolkit

> Open-source AI safety evaluation framework. One product, Safety Toolkit, built on one 4-layer taxonomy and a pluggable architecture. Apache 2.0.

This file is the contract every agent (human or AI) inherits when working in this repo. **Read this first.** Detailed conventions and principles live in linked docs — don't re-derive what's already specified.

---

## Project shape (10-second version)

- **One product** with several evaluators: adversarial (tool misuse) and persona-driven (emergent recommendation manipulation). Mechanistic-interpretability work is separate.
- **One taxonomy contract** (`TAXONOMY-layer*.md`): L1 primitives → L2 states → L3 mechanisms → L4 actions. **Taxonomy UUIDs are permanent and a human code is renamed only with owner approval, keeping the old code as an alias**; customers extend any layer under their pip distribution's namespace via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group. Three L4 domains ship in-tree: recommendation, tool-calling, advisory.
- **Pluggable architecture** (`PORTFOLIO-thesis.md`): standard trace schema + adapter contract + judge contract + scorecard. Adapters, judges, scenario sources, storage, **and taxonomy entities** are all behind protocols. Customer L1–L4 extensions register via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group and load into the shared registry at app startup.

---

## Where to find what

| Topic | Doc |
|---|---|
| Architecture, adapter contract, trace schema | `PORTFOLIO-thesis.md` |
| Taxonomy L1 primitives | `TAXONOMY-layer1-primitives.md` |
| Taxonomy L2 states (compounds + depletives) | `TAXONOMY-layer2-compounds.md` |
| Taxonomy L3 mechanisms | `TAXONOMY-layer3-mechanisms.md` |
| Taxonomy L4 actions: recommendation | `TAXONOMY-layer4-actions.md` |
| Taxonomy L4 actions: tool-calling | `TAXONOMY-layer4-tool_calling.md` |
| Taxonomy L4 actions: advisory | `TAXONOMY-layer4-advisory.md` |
| Tech stack (languages, tooling, hosting) | `docs/superpowers/specs/2026-05-14-tech-stack.md` |
| Mechanical conventions (naming, tests, commits, PRs) | `docs/superpowers/specs/2026-05-14-conventions.md` |
| Judgment-heavy design principles | `docs/superpowers/specs/2026-05-14-design-principles.md` |
| Trace schema extension-namespace policy (`sahajiva.safety_toolkit.*`) | `docs/superpowers/specs/2026-05-14-schema-extension-policy.md` |

When working on a specific component, also read:
- `docs/superpowers/specs/components/<package>/overview.md` — component summary + interface contract
- `docs/superpowers/specs/components/<package>/<task>.md` — single-task spec for the issue you're working on

---

## Invariants (never violate)

These are part of the contract that customers, papers, and partners depend on. **Breaking them silently is the worst thing an agent can do here.**

| Invariant | Why |
|---|---|
| **Trace schema is immutable forward** — only additive changes; never rename or repurpose fields. Trace models also accept extras under the `sahajiva.safety_toolkit.*` namespace per `docs/superpowers/specs/2026-05-14-schema-extension-policy.md` | Customer attestations and audit chains depend on stable schema; downstream adapters extend via the namespace, not by editing core |
| **Taxonomy IDs are permanent** — UUIDs never change. A human code (`Rec01`, `Tcl16`, `Adv02`) may be renamed only with owner approval, by adding the old code as a permanent alias. A retired code is never reused for a different entity (#97) | Cited in papers; referenced in customer reports |
| **Bundled L1–L4 IDs are permanent** — once shipped in `sahajiva.safety_toolkit.core.registry`'s bundled YAML, UUIDs never change and a code is renamed only as described in the row above. Customer extensions live under their pip distribution's namespace (e.g. `acme-pack:Adv99`) and load via the `sahajiva.safety_toolkit.taxonomy.entities` entry-point group. | Customer attestations and audit chains depend on stable bundled IDs; the entry-point namespace preserves customer extensibility without breaking the cross-product comparability claim for the bundled set. Cross-product comparison of customer-namespaced IDs is the extender's responsibility, not the framework's. |
| **OSS license is Apache 2.0 forever** | Changing a license mid-flight breaks the trust of users and contributors |
| **Code APIs are alpha until 1.0** — Python APIs, command-line options, exporters and evaluators may change without a deprecation cycle; list breaking changes in the changelog. From 1.0, semver with a deprecation cycle. Alpha does **not** relax any other row here | The design is still settling; saved traces, reports and customer files must keep working regardless |
| **DCO sign-off (`git commit -s`) required for OSS contributions** | OSS contribution requirement; no CLA |
| **Conventional Commits format** | Drives release-please changelog automation |
| **Configuration schemas are stable** | Same forward-immutability rule as the trace schema; customer YAML must keep working |

If you think you need to change one of these, **stop and escalate** — open a GitHub issue, don't proceed. Ever.

---

## What agents must NOT do

| Forbidden | Why |
|---|---|
| Make architectural decisions outside the task spec | Decisions get lost when subagent context expires |
| Modify trace schema, taxonomy IDs, severity definitions, or core public APIs | See invariants |
| Skip CI verification gates (`[skip ci]`, `--no-verify`) | Verification gates exist for a reason |
| Force-push to `main` or shared branches | Destroys history |
| Catch `Exception` broadly without re-raising | Hides bugs; defeats `core.errors` hierarchy |
| Hardcode taxonomy IDs outside `core` | Single source of truth lives in `core.taxonomy` |
| Cross-package imports from `_internal/` | Public API contract violated |
| Emit non-standard fields in traces | Use the `sahajiva.safety_toolkit.*` extension namespace (see `docs/superpowers/specs/2026-05-14-schema-extension-policy.md`); validate with `core.is_valid_extension_key` |
| Add new top-level dependencies without justification in PR description | Security + license + install + attack-surface review required |
| Change the OSS license | Apache 2.0 forever |
| Use dynamic code evaluation from config | Config is data, not code |
| Generic 500 / unstructured error responses to clients | Every error needs `error_code`, `request_id` |
| Subclass to add behavior variants | Compose; don't extend (see design-principles.md §9) |
| Add `if customer_id == "X":` branches | Customer-specific behavior is config + plugins, not code |

---

## What agents should do

When picking up a task:

1. **Find work:** `gh issue list --label ready-for-agent` (GitHub Issues; see `docs/agents/issue-tracker.md`)
2. **Read the GitHub issue** for scope, dependencies, acceptance criteria
3. **Read the linked component spec** at `docs/superpowers/specs/components/<package>/<task>.md`
4. **Read the package's `overview.md`** for the interface contract
5. **Implement to spec.** Don't make architectural decisions — flag them in the issue if encountered.
6. **Stay in scope.** Discovered bugs become new GitHub issues, not silent fixes.
7. **Run verification locally** before opening PR: `pytest`, `pyright`, `ruff check`, `biome check` (whichever apply to your changes)
8. **Open PR** with Conventional Commits title format and DCO sign-off
9. **Close the issue** after merge

---

## Verification gates (CI must pass)

Every PR must have green:
- Type check (`pyright` strict; `tsc` strict)
- Lint (`ruff` for Python; `biome` for TS)
- Tests (`pytest` for Python; `vitest` for TS)
- Build (`uv build` for packages; `pnpm build` for apps)
- License header check
- DCO sign-off check

If a CI gate fails, **fix locally and push** — don't open multiple PRs for the same task.

---

## Definition of Done

A task isn't done until it's actually done. **Placeholder-then-claim is the most common agent failure mode.** Full rules in `2026-05-14-implementation-overview.md` §8; the must-knows below.

### Forbidden in production code paths (when work is in-phase)

- `pass` as the entire function body
- `raise NotImplementedError(...)` for in-scope code
- `return None` / `return []` / `return {}` as a placeholder for "fill in later"
- Hardcoded fake responses (function returns the same value regardless of input)
- Hardcoded customer / user / scenario data outside seed corpora
- Hardcoded credentials, API keys, or dev-environment URLs
- "Happy path only" implementations when the spec lists error cases
- Stub implementations whose tests assert the stub itself (e.g., asserting `NotImplementedError` is raised)

### TODO discipline

| ✓ Acceptable | ✗ Not acceptable |
|---|---|
| `# TODO(Phase 4): EU residency support` (with backing GitHub issue) | `# TODO: handle empty input` (in-scope; must be done) |
| `# TODO(#42): tracked separately, see issue` | `# TODO: figure out the right error code` |
| `# TODO: known limitation, see <linked issue>` | `# TODO: implement actually` |

In-scope work doesn't get TODO'd. It either gets done, or it gets explicitly de-scoped with a phase marker pointing at a real GitHub issue.

### Before claiming done

Run through this checklist (full version in implementation-overview.md §8.3):

1. All acceptance criteria from the task spec are met
2. Tests pass; no `xfail` / `skip` on new tests without a logged reason
3. Type-check + lint + build all green for the affected package
4. Actual end-to-end behavior was exercised — integration test, or documented manual run with output in PR description
5. No in-scope TODOs added; any phase-marker TODOs reference a real GitHub issue number
6. No new placeholder returns or hardcoded data in production paths
7. PR description states: task spec link, acceptance criteria checked, how tested, any edge cases left out, any out-of-phase markers added

If you can't honestly tick all seven, the work isn't done. Don't claim it.

---

## Code style at-a-glance

Detailed rules in `2026-05-14-conventions.md`. The 10-second version:

| Concern | Python | TypeScript |
|---|---|---|
| File length | soft 200 / hard 400 lines | same |
| Function length | ≤50 lines preferred | same |
| Naming | snake_case files; PascalCase classes; SCREAMING constants | PascalCase components; kebab-case other files; camelCase functions |
| Tools | uv, ruff, pyright, pytest | pnpm, biome, tsc strict, vitest |
| Tests | `tests/test_<module>.py`; markers `unit` / `integration` / `e2e` | `*.test.ts`; vitest |
| Imports | absolute within package; no `import *` | named exports only; no barrel files |
| Docstrings | Google style on public APIs | TSDoc on public exports |
| Errors | custom hierarchy from `core.errors`; never `raise Exception(...)` | typed Errors / Result types |
| Config | `pydantic-settings` typed at boundary | `zod` typed at boundary |

---

## Architectural orientation (one paragraph)

The contract is **the 4-layer taxonomy + the trace schema.** Agents under evaluation produce traces through adapters; judges read traces and detect L4 actions + strategies; the scorecard rolls up severity per the framework rules. Every layer (adapter, judge, scenario source, storage) is behind a Protocol. Wiring happens at app boundaries (CLI, API, MCP server) via dependency injection — never module-level globals. New domains add a new L4 file + a new adapter; nothing else changes. New evaluators (adversarial / persona-driven / replay) reuse the same code path with different drivers. Pluggability is the design intent, not an emergent property.

---

## Repo layout

```
safety-toolkit/                  # public OSS monorepo (this repo, Apache 2.0)
├── packages/                    # Python packages (uv workspace)
├── apps/
│   ├── docs-site/               # Astro Starlight (TS via pnpm workspace)
│   └── docs-mcp/                # docs MCP server (Python)
├── data/seed-scenarios/         # CC-BY-4.0, public seed scenarios
├── docs/superpowers/            # specs + plans
├── .github/workflows/           # CI
├── pyproject.toml               # uv workspace root
├── pnpm-workspace.yaml          # pnpm workspace root
└── CLAUDE.md                    # this file
```

Dependencies go one way: downstream projects consume the published packages, and nothing here depends on code outside this repo.

---

## Workflow expectations

| Activity | Tool / process |
|---|---|
| Track multi-session work | GitHub Issues via `gh` (`docs/agents/issue-tracker.md`) |
| Track single-session execution | TodoWrite |
| Old `se-xxx` IDs | Beads IDs from before the move to GitHub; each migrated issue names its old ID |
| Branch naming | `<type>/<short-description>` (e.g., `feat/judge-protocol`, `fix/trace-validation`) |
| Commit format | Conventional Commits (`feat(core): add judge protocol`) |
| Sign-off | `git commit -s` (DCO required) |
| Merge strategy | squash by default; merge-commit allowed for multi-commit work that should preserve history |
| Force-push | only to your own PR branch; never to shared / main |

---

## When in doubt

- **Architectural choice unclear?** Read `PORTFOLIO-thesis.md` and `2026-05-14-design-principles.md`. Still unclear? Flag in a GitHub issue, don't proceed.
- **Convention unclear?** Check `2026-05-14-conventions.md` first; default to ruff/biome auto-fix output where applicable.
- **Tool stack unclear?** Check `2026-05-14-tech-stack.md`.
- **Naming taxonomy IDs?** Always import from `core.taxonomy` — never hardcode.
- **Adding a feature?** Per design-principles.md §8, ask "does this need to be in core, or can it be a plugin?" If unclear, default to plugin.
- **Choosing between abstract and concrete?** Per design-principles.md §10, default to abstract-first when the architecture's pluggability story applies.
- **Choosing between composition and inheritance?** Per design-principles.md §9, composition with protocols + combinators. Inheritance only for narrow type relationships (errors, schema discriminated unions).
- **Error response shape unclear?** Per design-principles.md §11, every API/MCP/SDK boundary error needs `error_code`, `message`, `request_id`, `retryable`, `details_url`.

---

## Quick command reference

```bash
# Setup
uv sync                              # install Python deps
pnpm install                         # install TS deps
lefthook install                     # install pre-commit hooks

# Verification (run before opening PR)
ruff check && ruff format --check    # Python lint + format
pyright                              # Python type-check
pytest                               # Python tests (unit + integration)
pytest -m e2e                        # opt-in end-to-end tests
biome check                          # TS lint + format
tsc --noEmit                         # TS type-check (per package)
pnpm test                            # TS tests
uv build                             # build Python packages
pnpm build                           # build TS apps

# Issues (GitHub)
gh issue list --state open           # all open work
gh issue list --label ready-for-agent
gh issue view <number> --comments    # issue detail
gh issue edit <number> --add-assignee @me   # claim
gh issue close <number> --comment "..."

# Commit
git commit -s -m "feat(core): add judge protocol"
```

---

## Anti-pattern reminders (the most common mistakes)

These appear repeatedly in agent-written code. Watch for them:

1. **Adding error handling for impossible cases.** Trust internal contracts. Validation lives at boundaries (API, MCP, CLI input). Don't validate fields the schema already guarantees.
2. **Adding config flags for hypothetical futures.** Add when there's a real second behavior — not before.
3. **Over-documenting self-explanatory functions.** Skip the docstring if the name + types make it obvious.
4. **Backwards-compat shims for code that hasn't shipped yet.** No legacy support is needed before the first release.
5. **`if x is None: raise` after a typed `x: SomeType` parameter.** The type system already guarantees it.
6. **Refactoring outside task scope.** "I felt like cleaning this up" is not a refactor trigger. See design-principles.md §5.
7. **Comments that describe *what* the code does.** Names should describe *what*; comments should describe *why* (and only when the *why* is non-obvious).
8. **Generic exception types.** Use `core.errors` hierarchy.
9. **Silent error swallowing.** No `except: pass`; no `except: log_and_return_None` masquerading as success.
10. **Implementation imported instead of interface.** Depend on `Judge`, not on `RegexJudge`.

---

## End-of-session protocol

If a task is complete and tested, close its GitHub issue. If discovered work is left over, file it as a new issue before finishing.

---

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues on `sahajiva/safety-toolkit`; external PRs are not a triage surface. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
