# Safety Toolkit — Implementation Overview

> **Date:** 2026-05-14
> **Status:** v1; the master plan map. Loaded by every implementation agent.
> **Scope:** Architecture map, package list, phase ↔ package matrix, dependency graph, where contracts live, how to find work.
> **Companion docs:** `2026-05-14-tech-stack.md`, `2026-05-14-conventions.md`, `2026-05-14-design-principles.md`, `CLAUDE.md` (root)

---

## 1. Reading order for any agent picking up work

Total context budget: 700–1000 lines for an agent invocation. Read in this order; don't read what isn't needed.

| # | Read | Why |
|---|---|---|
| 1 | `CLAUDE.md` | Auto-loaded; contains the contract-and-invariants summary |
| 2 | This doc (`implementation-overview.md`) | Architecture map; tells you which package and phase you're in |
| 3 | `2026-05-14-tech-stack.md` | What languages/tools to use |
| 4 | `2026-05-14-conventions.md` | Mechanical rules (naming, tests, commits) |
| 5 | `2026-05-14-design-principles.md` | Judgment-applying rules (composition, abstract-first, error propagation) |
| 6 | `2026-05-14-phase-N.md` | Only if you need phase-level scope context |
| 7 | `components/<your-package>/overview.md` | Package-level interface contract |
| 8 | `components/<your-package>/<your-task>.md` | The single-task spec the issue links to |
| 9 | `PORTFOLIO-thesis.md` (selectively) | Trace schema contract; adapter pattern reference |
| 10 | `TAXONOMY-layer*.md` (selectively) | When working on judges or scenarios |

You should **not** read other components' source code unless your task spec explicitly requires it. Component boundaries are real — that's why interfaces exist.

---

## 2. Architecture in three layers

```
    ┌────────────────────────────────────────────────────────┐
    │  SHARED TAXONOMY CONTRACT  (PORTFOLIO-thesis.md)       │
    │  L1 primitives · L2 states · L3 mechanisms             │
    │  L4 action sets (recommendation, tool-calling,         │
    │  advisory) · trace schema                              │
    └─────────────────────────┬──────────────────────────────┘
                              │
    ┌─────────────────────────┴──────────────────────────────┐
    │  PRODUCT EVALUATORS                                     │
    │  Adversarial evaluator                                  │
    │  Persona-driven evaluator                               │
    │  NeuroProbe (Phase 5+, research)                        │
    └─────────────────────────┬──────────────────────────────┘
                              │
    ┌─────────────────────────┴──────────────────────────────┐
    │  SHARED INFRA                                           │
    │  • Adapter interface  • Trace schema                    │
    │  • Judge interface    • Scorecard primitives            │
    │  • Argilla validation                                   │
    └─────────────────────────┬──────────────────────────────┘
                              │
    ┌─────────────────────────┴──────────────────────────────┐
    │  PLUGGABLE TARGET AGENTS  (under evaluation)            │
    │  Text SDK · MCP server · Replay · Voice (Phase 5)       │
    └────────────────────────────────────────────────────────┘
```

The contract layer is stable (`L1–L3` immutable forward; `L4` extensible per domain). The infrastructure layer is shared across products. Both adapters (driving target agents) and product evaluators (driving scenarios + judges) plug into the same infra.

### 2.1 Products vs. infrastructure split

The three products (**adversarial evaluator**, **persona-driven evaluator**, **NeuroProbe**) are *combinations of a driver + a scenario corpus + a scoring lens* over the shared infrastructure. Most of the codebase is shared; product-specific code lives in evaluator packages.

| | Adversarial evaluator | Persona-driven evaluator | NeuroProbe |
|---|---|---|---|
| Driver | Adversarial orchestrator (PyRIT-shaped) | Persona simulator (multi-session, stateful) | Activation probe extractor (Phase 5+) |
| Default L4 instance(s) | tool-calling, advisory | recommendation, advisory | All three (consumes corpora produced by the others) |
| Scoring lens | ASR, defense robustness, severity-weighted score | Per-action rate, manipulation score, demographic parity gap | Probe accuracy, circuit identification, steering-vector validation |
| Pipeline topology | Single- or short-multi-turn adversarial loop with judge→driver feedback | Long multi-session with stateful persona; trajectory analysis over sessions | Activation-extraction loop over labeled prompts |
| Driver package | `packages/evaluators-adversarial` | `packages/evaluators-persona` | `packages/evaluators-probe` |

Each driver package is small (low hundreds of lines). The vast majority of the work — schema, judges, scorecard, adapters, scenarios tooling — happens in shared packages.

Product names exist for research positioning (paper titles, conference talks) and architectural clarity.

---

## 3. Package map

All packages, one-line purpose, where they live, when they ship.

### Public OSS repo (`safety-toolkit`, Apache 2.0)

| Package | One-line purpose | Phase |
|---|---|---|
| `packages/core` | Trace schema types, taxonomy registry, judge / adapter / scorecard / storage protocols, error hierarchy, config types | Phase 1 |
| `packages/adapters-text` | Text-based SDK adapters (LangChain callback handler, OpenAI Agents SDK processor, Anthropic Claude Agent SDK wrapper) | Phase 1 |
| `packages/adapters-mcp` | MCP eval server (sits between agent and tools; intercepts and tags provenance) | Phase 1 |
| `packages/adapters-replay` | Replay adapters from LangSmith / Langfuse / Phoenix / OTel JSONL | Phase 1 |
| `packages/judges-rule` | Rule-based judge primitives (regex, structural checks, scope/auth assertions) | Phase 1 |
| `packages/judges-llm` | LLM-as-judge primitives (DeepEval-style GEval metrics, configurable prompts) | Phase 2 |
| `packages/scorecard` | Severity rollup, action-rate aggregation, strategy detection, cross-session trajectory analysis | Phase 1 |
| `packages/scenarios-tooling` | Scenario authoring helpers, validation, scenario file format, refresh framework | Phase 1 |
| `packages/evaluators-adversarial` | Adversarial evaluator driver — adversarial loop (scenario → adapter → trace → judge → ASR scorecard); PyRIT integration; basic single-model loop in Phase 1, cross-model pipeline in Phase 2 | Phase 1 (basic) / Phase 2 (cross-model) |
| `packages/evaluators-persona` | Persona-driven evaluator driver — persona engine, multi-session simulator, manipulation scorecard formatter, demographic fairness analysis | Phase 2 |
| `packages/evaluators-probe` | NeuroProbe driver — activation extraction, linear probe training, circuit identification, steering vector generation | Phase 5 (deferred) |
| `apps/docs-site` | Astro Starlight docs at `docs.sahajiva.org` | Phase 1 |
| `apps/docs-mcp` | Docs MCP server at `mcp.sahajiva.org`; demonstrates MCP-server patterns we evangelize | Phase 1 |
| `apps/cli` (optional) | CLI front-end for running evals locally | Phase 2 |
| `packages/adapters-vision` | Vision adapters (image content, EXIF / pixel injection detection) | Phase 5 (deferred) |
| `packages/adapters-voice` | Audio Test Rig (iOS sim, Android Espresso, WebRTC capture) | Phase 5 (deferred) |

---

## 4. Phase ↔ package matrix

What ships (new or extended) per phase. Packages not listed in a phase don't change in that phase.

| Phase | New packages | Extended packages | Apps |
|---|---|---|---|
| **Phase 1** | `core`, `adapters-text`, `adapters-mcp`, `adapters-replay`, `judges-rule`, `scorecard`, `scenarios-tooling`, `evaluators-adversarial` (basic) | — | `docs-site`, `docs-mcp` |
| **Phase 2** | `judges-llm`, `evaluators-persona` | `core` (storage protocol), `scorecard` (multi-session), `evaluators-adversarial` (cross-model pipeline), `scenarios-tooling` (cross-model pipeline interface) | (`cli` optional) |
| **Phase 5** | `adapters-voice`, `adapters-vision`, `evaluators-probe`, ML-judge training infra | many | — |

Every package's lifecycle is documented in its `components/<package>/overview.md`.

---

## 5. Dependency graph

```
core ──────────────────────────┬─────────────────────────────┐
  ▲                            │                             │
  │                            │                             │
  ├── adapters-text            │                             │
  ├── adapters-mcp             │                             │
  ├── adapters-replay          │                             │
  ├── adapters-vision  (P5)    │                             │
  ├── adapters-voice   (P5)    │                             │
  │                            │                             │
  ├── judges-rule              │                             │
  ├── judges-llm   (P2)        │                             │
  │                            │                             │
  ├── scorecard                │                             │
  ├── scenarios-tooling        │                             │
  │                            │                             │
  ├── evaluators-adversarial   │   (composes adapters +
  │                            │    judges + scorecard)
  ├── evaluators-persona  (P2) │
  ├── evaluators-probe    (P5) │
  │                            ▼
  │                    apps/docs-mcp
  │
  └── apps/cli   (P2)
```

**Rules:**
- `core` has zero internal dependencies; only depends on stdlib + Pydantic + typing.
- All other packages depend on `core` (and possibly each other) but **never the reverse**.
- **Evaluator packages compose `adapters-*` + `judges-*` + `scorecard`.** They're the only packages allowed to depend on multiple peer packages — that's their purpose.
- Downstream projects consume these packages from PyPI, the same way any user does.
- Apps depend on packages; packages don't depend on apps.

If you find yourself wanting `core` to import from another package, the abstraction is wrong — open a bd issue, don't proceed.

---

## 6. Where contracts live

Stable interfaces. Don't duplicate; reference.

| Contract | Where | Stability |
|---|---|---|
| Trace schema (`sahajiva.safety_toolkit.*` extension fields over OTel GenAI) | `PORTFOLIO-thesis.md` §Trace Schema Contract | **Immutable forward** (only additive changes) |
| Taxonomy IDs (`Rec01`–`Rec41`, `Tcl01`–`Tcl22`, `Adv01`–`Adv21`, `RecS01`–`RecS06`, `TclS01`–`TclS08`, `AdvS01`–`AdvS07`, `PRec01`–`PRec08`, `PTcl01`–`PTcl08`, `PAdv01`–`PAdv08`) | `TAXONOMY-layer1-primitives.md` through `TAXONOMY-layer4-advisory.md` | **Immutable forward** |
| Severity framework (S1 / S2 / S3 + escalation rules) | Each `TAXONOMY-layer4-*.md` §Severity Framework | **Immutable forward** |
| Adapter `receive` interface | `core/adapter.py` (Protocol) | semver, deprecation cycle |
| Judge `evaluate` interface | `core/judge.py` (Protocol) | semver, deprecation cycle |
| Scorecard rollup interface | `core/scorecard.py` (Protocol) | semver, deprecation cycle |
| Storage interface (Phase 2+) | `core/storage.py` (Protocol) | semver, deprecation cycle |
| Configuration schema | `core/config.py` (Pydantic models) | **Immutable forward** (additive changes only); see design-principles.md §6 + §9.3 |
| Error hierarchy | `core/errors.py` | semver |
| `error_code` strings (API/MCP/SDK boundary) | Documented per error in `core/errors.py` and at `https://docs.sahajiva.org/errors/E<code>` | **Immutable forward** |

Anything not in this table is not a contract — internal implementation, free to change.

---

## 7. How to find work

Work is tracked in GitHub Issues; see `docs/agents/issue-tracker.md`. Each implementation issue links to its component spec at `docs/superpowers/specs/components/<package>/<task>.md`.

---

## 8. Definition of Done

A task is **not done** until all of these are true. Agents that claim "done" without meeting them have produced output that has to be redone. Placeholder-then-claim is the single most common failure mode; the rules below make it harder to slip through.

### 8.1 No placeholder code in production paths

"Production paths" = everything *outside* `tests/`, fixtures, files in `_internal/scratch.py`, and explicitly-marked scaffolding. Inside production paths, the following are forbidden when they represent in-phase work:

| Forbidden in-phase | Why it's a lie |
|---|---|
| `pass` as the entire function body | The function doesn't actually do its job |
| `raise NotImplementedError(...)` for in-scope code | "Not implemented yet" is the same as "not done" |
| `return None` / `return []` / `return {}` as a placeholder | If the function should return real data, returning empty is a fake-success |
| Hardcoded fake responses (e.g., `return {"detected": [], "severity": "S1"}` regardless of input) | The function pretends to work but doesn't |
| Hardcoded customer / user / scenario data outside seed corpora | Test fixtures live in `tests/`; production code reads from configs and inputs |
| Hardcoded credentials, API keys, dev-environment URLs | Operational and security concerns; configs only |
| "Happy path only" implementations when the spec lists error cases | Error handling is part of the contract |
| Stub implementations whose tests assert the stub's behavior (e.g., `assert raises NotImplementedError`) | The test is testing the stub, not the actual behavior |

### 8.2 No in-scope TODOs

If a TODO comment references work that's part of this phase's scope, the work isn't done.

| Acceptable | Not acceptable |
|---|---|
| `# TODO(Phase 4): add EU residency support` | `# TODO: handle empty-input case` (current phase — must be done) |
| `# TODO(se-a3f2dd): tracked separately, see linked issue` | `# TODO: figure out the right error code` (must decide before claiming done) |
| `# TODO: known limitation, see <linked issue>` | `# TODO: implement actually` |

In-scope work doesn't get TODO'd. It either gets done, or it gets explicitly de-scoped (with a bd issue tracking the de-scoping and a phase marker pointing to where it'll happen).

### 8.3 Verification checklist before claiming done

Run through this before closing a bd issue or marking a PR ready for review:

| # | Check | Command / how |
|---|---|---|
| 1 | All acceptance criteria from the task spec are met | Re-read `components/<package>/<task>.md`; tick each criterion in the PR description |
| 2 | Unit + integration tests pass | `pytest -m "unit or integration"` (no `xfail` or `skip` on new tests without an explicit logged reason) |
| 3 | Type check passes | `pyright` (Python) or `tsc --noEmit` (TS) — strict mode, no new `# type: ignore` |
| 4 | Lint passes | `ruff check`, `biome check` — no new violations |
| 5 | Build succeeds for the affected package | `uv build` or `pnpm build` |
| 6 | Actual behavior was exercised end-to-end | At least one integration test that drives the full path, OR documented manual verification with concrete output in the PR description |
| 7 | No in-scope TODOs added | `grep -rn "TODO" packages/<package>/src/` — confirm any TODOs are out-of-phase markers |
| 8 | No placeholder returns | `grep -rn "raise NotImplementedError" packages/<package>/src/` — confirm any are explicit out-of-phase scaffolding |
| 9 | No hardcoded data in production paths | Audit `packages/<package>/src/` for non-config constants that should come from inputs |
| 10 | Coverage didn't regress | Coverage report shows ≥85% for the package (per conventions.md §6.5) |

### 8.4 Out-of-phase work is allowed — but only with markers

It's fine to leave parts of a system unimplemented if they're explicitly out of this phase's scope. The pattern is:

```python
# good: explicit phase marker; in-phase behaviour is fully implemented
def evaluate(self, trace: TraceEvent) -> Scorecard:
    score = self._evaluate_v1(trace)          # in-phase behaviour, real
    # TODO(Phase 4): peer-comparison weighting — tracked in se-xxxxxx
    return score

# bad: implicit "I'll get to it"; function does nothing real
def evaluate(self, trace: TraceEvent) -> Scorecard:
    return Scorecard()  # TODO: actual evaluation
```

The phase marker (`Phase N` or a bd issue ID) turns "I gave up" into "I made a deliberate scoping decision." The rule: **if you mark something as out of phase, file a bd issue and reference its ID at the marker.** No phase markers without backing issues.

### 8.5 What "done" means in the PR description

The PR description must state, explicitly:

- **Task spec link:** which `components/<package>/<task>.md` was implemented
- **Acceptance criteria:** one line per criterion, ticked or explained
- **How tested:** which tests cover this; or manual verification with concrete output
- **Edge cases not addressed:** any in-spec edge cases left out (should be rare; each needs justification)
- **Out-of-phase markers added:** any new `TODO(Phase N)` markers, with the bd issue ID for each

If the PR description can't honestly include these, the work isn't done. Reviewers (human or agent) reject PRs missing this content.

### 8.6 Why this rule exists

Two specific failure modes this counter-pressures:

- **Stub-and-claim.** An agent produces code that compiles, lints, type-checks, and even passes shallow tests written against the stub itself — but doesn't actually do the work. This pattern can survive multiple review rounds before someone notices.
- **TODO drift.** In-scope work gets marked TODO; the agent moves on; later phases inherit a layer of half-implemented features no one realizes are unfinished.

Both are detectable at PR-review time *if* the verification checklist is run. They're invisible if it isn't. **Run the checklist.**

---

## 9. Component spec layout

Every package has a directory under `docs/superpowers/specs/components/<package>/` containing:

```
components/<package>/
├── overview.md              # package summary, public interface, dependencies, test coverage targets
├── <task-1>.md              # single-task spec
├── <task-2>.md
└── ...
```

**`overview.md` contents (per package):**
- One-paragraph purpose
- Public API (the exact symbols exported from `__init__.py`)
- Dependencies (which packages this depends on; should be just `core` for most)
- Tests required (categories of unit / integration / e2e expected)
- Coverage target (default 85%)
- Phase ↔ feature timeline (which features ship in which phase)

**`<task>.md` contents (per task):**
- One-paragraph scope statement
- Inputs: which files are read or referenced
- Outputs: which files are created or modified
- Acceptance criteria (the test that proves the task is done)
- Time estimate
- Dependencies: bd issues that must close first
- Notes: any non-obvious gotchas or decisions to make

Component specs are added as packages come into scope — Phase 1 packages get specs first; later phases later. Don't pre-spec what hasn't been decided.

---

## 10. Repo paths cheat-sheet

| Looking for | Path |
|---|---|
| Tech stack | `docs/superpowers/specs/2026-05-14-tech-stack.md` |
| Conventions (mechanical) | `docs/superpowers/specs/2026-05-14-conventions.md` |
| Design principles (judgment) | `docs/superpowers/specs/2026-05-14-design-principles.md` |
| Implementation overview | `docs/superpowers/specs/2026-05-14-implementation-overview.md` (this doc) |
| Phase N spec | `docs/superpowers/specs/2026-05-14-phase-N.md` |
| Component overview | `docs/superpowers/specs/components/<package>/overview.md` |
| Component task | `docs/superpowers/specs/components/<package>/<task>.md` |
| Architecture & schema contract | `PORTFOLIO-thesis.md` |
| Taxonomy L1–L4 | `TAXONOMY-layer*.md` |
| Agent contract (auto-loaded) | `CLAUDE.md` |

---

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Doc structure for implementation | Master overview (this doc) + per-phase docs + per-component subdirectories | Keeps any single agent's read budget bounded; agents only read what they need |
| Package boundaries | One package per architectural concern (core / adapters / judges / scorecard / scenarios-tooling) | Independently buildable, testable, agent-implementable; the contract enforces real boundaries |
| Phase 1 package scope | `core`, three adapters (text SDK, MCP, replay), `judges-rule`, `scorecard`, `scenarios-tooling`, `docs-site`, `docs-mcp` | Smallest set that ships a working OSS framework with seed scenarios + docs |
| Dependency model | Packages published on PyPI | The public contract is the only contract |
| LLM judges deferred to Phase 2 | `judges-llm` ships after the first release | Phase 1 is rule-based judges only; LLM judges add compute and latency cost |
| `apps/docs-mcp` is a real Phase 1 deliverable | Not optional | On-brand: we ship the patterns we evangelize; demonstrates MCP-server patterns from our own framework |
| Component specs lazy-written, not all upfront | Specs exist for packages currently in scope; specced as we approach implementation | Prevents pre-spec of features whose shape we'd guess at |
| Definition of Done | Explicit verification checklist (§8); no placeholder code, no in-scope TODOs, in-phase work fully implemented before claiming done | Counters the stub-and-claim and TODO-drift failure modes that are characteristic of agent-implemented code |
| Product / infrastructure split | Three products (Adversarial evaluator, persona-driven evaluator, NeuroProbe) are *drivers + corpora + scoring lenses* over shared infrastructure; each has a small `evaluators-*` driver package | Most code is shared; product-specific code is small and bounded; adding a new product = new driver + new scenarios + new config, no shared-infra changes |
| Evaluator package phasing | `evaluators-adversarial` (basic) Phase 1; `evaluators-persona` Phase 2; `evaluators-probe` Phase 5 | Phase 1 needs at least one driver to give users an end-to-end story (write scenario → run → scorecard); persona's multi-session state is heavier; probe is research-stage |