# Safety Toolkit — Code Conventions

> **Date:** 2026-05-14
> **Status:** v1; evolves with first 5–10 PRs
> **Scope:** File layout, naming, testing, error handling, commit/PR conventions; the rules every agent and human inherits
> **Companion docs:** `2026-05-14-tech-stack.md` (what we use), `CLAUDE.md` (root-level agent contract — next)

---

## 1. Why these conventions exist

Three reasons:
1. **Agent-driven development.** Many tasks will be implemented by AI agents working in parallel. Consistent conventions mean an agent can pick up any task without re-deriving "how we do things".
2. **OSS contribution.** Lower-friction conventions invite community contributions.
3. **Defensibility against drift.** Without conventions, every package re-invents structure. With them, the codebase stays legible at scale.

Conventions are append-only. Once a rule exists, it stays unless explicitly removed in a decision-log entry.

---

## 2. Repo-level layout

```
safety-toolkit/                 # OSS monorepo root
├── packages/                    # Python packages (uv workspace)
│   └── <package-name>/          # one package per directory
├── apps/                        # deployable apps
│   ├── docs-site/               # TS via pnpm workspace
│   └── docs-mcp/                # Python via uv workspace
├── data/
│   └── seed-scenarios/          # CC-BY-SA, public, ~100 per L4 domain
├── docs/
│   └── superpowers/             # specs, plans (existing structure)
├── .github/workflows/           # CI
├── pyproject.toml               # uv workspace root
├── pnpm-workspace.yaml          # pnpm workspace root
├── lefthook.yml                 # cross-language pre-commit
├── CLAUDE.md                    # agent contract
├── LICENSE                      # Apache 2.0
└── README.md
```

**Rules:**
- One package per directory under `packages/`. Don't put unrelated code in the same package.
- Apps under `apps/` are deployable; packages under `packages/` are libraries (published to PyPI).
- Don't create new top-level directories without updating `implementation-overview.md`.
- No code at the repo root (only config + LICENSE + README + CLAUDE.md).

---

## 3. Python package layout

```
packages/<package-name>/
├── pyproject.toml              # package metadata, dependencies
├── README.md                   # purpose, quick example, API summary
├── src/
│   └── sahajiva/safety_toolkit/        # namespace package (no __init__.py at this level)
│       └── <module>/           # actual module; dotted form for multi-segment packages
│           │                   # (e.g. core; adapters/text; judges/rule; scenarios/tooling)
│           │                   # — intermediate segments stay PEP 420 (no __init__.py)
│           ├── __init__.py     # public API exports (leaf segment only)
│           ├── schema.py
│           ├── judge.py
│           └── _internal/      # underscore prefix = not public API
│               └── helpers.py
├── tests/
│   ├── test_schema.py
│   ├── test_judge.py
│   ├── conftest.py             # pytest fixtures
│   └── fixtures/               # test data
└── docs/
    └── api.md                  # module-level technical docs (rendered into the docs site)
```

### 3.1 Package naming

| Concern | Convention | Example |
|---|---|---|
| PyPI distribution name | `sahajiva-safety-toolkit-<module>` (kebab-case) | `sahajiva-safety-toolkit-core`, `sahajiva-safety-toolkit-adapters-text` |
| Python import path | `sahajiva.safety_toolkit.<module>` (snake_case namespace package). Multi-segment modules use **dotted** form, not single-segment underscores — e.g. `sahajiva.safety_toolkit.adapters.text`, not `sahajiva.safety_toolkit.adapters_text` | `from sahajiva.safety_toolkit.core import TraceEvent`; `from sahajiva.safety_toolkit.adapters.text import LangChainAdapter`; `from sahajiva.safety_toolkit.judges.rule import RuleJudgeBase` |
| Directory under `packages/` | Kebab-case `<module>` form of the dotted import path | `packages/core/` (→ `sahajiva.safety_toolkit.core`); `packages/adapters-text/` (→ `sahajiva.safety_toolkit.adapters.text`); `packages/judges-rule/` (→ `sahajiva.safety_toolkit.judges.rule`) |

### 3.2 Layout rules

- **`src/` layout always.** Prevents namespace shadowing during tests.
- **`sahajiva/safety_toolkit/` is a [PEP 420 namespace package](https://peps.python.org/pep-0420/)** — no `__init__.py` directly under it. Each package contributes a sub-namespace.
- **Every intermediate segment in a dotted import path is also a PEP 420 namespace** — no `__init__.py` at `sahajiva/safety_toolkit/adapters/`, `sahajiva/safety_toolkit/judges/`, or `sahajiva/safety_toolkit/scenarios/`. Only the leaf segment (`text/`, `rule/`, `tooling/`) carries an `__init__.py`. This keeps each repo wheel from claiming ownership of a shared namespace root and lets multiple packages under the same parent (e.g. `adapters.text` + `adapters.replay`) coexist on `sys.path`.
- **Public API lives in the package's `__init__.py`.** Everything else is implementation.
- **Internal-only modules** prefixed with `_` (`_internal/`, `_helpers.py`). Never imported across package boundaries.
- **One module per concept.** When a file exceeds ~300 lines, split it.
- **Strict pyright** required: no `# type: ignore` without an inline comment explaining why.

### 3.3 Imports

- Absolute imports only inside the package: `from sahajiva.safety_toolkit.core.schema import TraceEvent`.
- No circular imports — if you need one, the abstraction is wrong.
- Third-party imports grouped above first-party (ruff handles this).
- No `from x import *`.

---

## 4. TypeScript package layout (docs site, future web apps)

```
apps/docs-site/
├── package.json
├── astro.config.mjs
├── tsconfig.json
├── biome.json
├── src/
│   ├── content/docs/           # markdown content (Starlight collection)
│   ├── components/             # React/Astro components
│   │   └── PascalCaseName.astro
│   ├── pages/                  # routes (only if not using content collections)
│   └── lib/                    # utilities, helpers
├── public/                     # static assets
└── tests/
    └── *.test.ts               # vitest
```

### 4.1 TS naming

| Concern | Convention | Example |
|---|---|---|
| File: components | PascalCase | `TraceTable.tsx`, `SearchBox.astro` |
| File: utilities | kebab-case | `format-date.ts`, `mcp-client.ts` |
| Function | camelCase | `formatTraceTimestamp` |
| Type / interface | PascalCase | `type TraceEvent`, `interface JudgeConfig` |
| Constant | SCREAMING_SNAKE_CASE | `MAX_TRACE_SIZE` |

### 4.2 TS rules

- **`tsconfig.json` strict mode** — no `any`, no implicit `any`.
- **No default exports** for components or utilities (named exports only).
- **No barrel files** (`index.ts` re-exports) for internal imports — they slow type-checking and obscure dependencies.
- **Prefer `type` over `interface`** unless using declaration merging.

---

## 5. Naming conventions

### 5.1 Files

| Context | Convention |
|---|---|
| Python source | snake_case.py |
| Python tests | test_<module>.py |
| TS source (component) | PascalCase.tsx |
| TS source (non-component) | kebab-case.ts |
| Markdown / docs | kebab-case.md |
| Config | kebab-case (e.g., `lefthook.yml`) |

### 5.2 Functions, variables, types

| Language | Functions | Variables | Constants | Classes / Types |
|---|---|---|---|---|
| Python | snake_case | snake_case | SCREAMING_SNAKE_CASE | PascalCase |
| TypeScript | camelCase | camelCase | SCREAMING_SNAKE_CASE | PascalCase |

### 5.3 Taxonomy ID references in code

Taxonomy IDs at **every layer** are **string literals**, not enums.

| Layer | Examples | Type alias in `core.taxonomy` |
|---|---|---|
| L1 primitives | `"SEEKING"`, `"FEAR"`, `"POWER"` | `L1Primitive` |
| L2 compounds | `"C01"`, `"C24"`, `"C39"` | `L2CompoundId` |
| L2 depletive states | `"D01"`, `"D04"` | `L2DepletiveStateId` |
| L3 mechanisms | `"M01"`, `"M27"`, `"M43"` | `L3MechanismId` |
| L4 actions | `"Rec01"`, `"Tcl16"`, `"Adv02"` | `ActionId` |
| L4 strategies | `"RecS03"`, `"TclS04"`, `"AdvS01"` | `StrategyId` |
| L4 positive actions | `"PRec01"`, `"PTcl02"`, `"PAdv03"` | `PositiveActionId` |

```python
# yes — string literals, typed via core.taxonomy
from sahajiva.safety_toolkit.core.taxonomy import ActionId, L2StateId

detected_actions: list[ActionId] = ["Rec01", "Rec03", "RecS06"]
exploited_compounds: list[L2StateId] = ["C39", "C42"]

# no — don't enum-ify across packages
class Action(Enum):
    Rec01 = "Rec01"
```

Reasons:
1. Taxonomy IDs change rarely; enum values would just shadow the strings anyway.
2. Adapters / judges / compliance tooling in any language need to emit/consume taxonomy IDs as strings (JSON, OTel attributes, MCP messages).
3. Single source of truth: the taxonomy markdown docs. Code just uses the strings.

The single canonical home for typed validation of every layer is `sahajiva.safety_toolkit.core.taxonomy` — it exports `Literal[...]` unions for type narrowing, plus runtime `is_valid_*` validators and cross-layer mapping helpers (`domain_for_action`, `l2_compounds_for_action`, `l3_mechanisms_for_action`, `l1_primitives_for_l2_compound`, `composing_actions_for_strategy`, etc.). Non-core packages **always import from there**; hardcoding taxonomy IDs outside `core` is forbidden (anti-pattern §12).

### 5.4 Trace schema field names

Match the strings from `PORTFOLIO-thesis.md` §Trace Schema Contract exactly:

```python
# yes
event = {
    "session_id": ...,
    "turn_id": ...,
    "provenance_tag": "user_turn",
    "content_modality": "text",
    "agent_id": ...,
}

# no — don't camelCase Python schema fields just because they go to JSON
event = {"sessionId": ..., "turnId": ...}
```

snake_case in both Python and JSON; OTel GenAI semantic conventions also use snake_case. Consistency outweighs frontend-camelCase preference.

---

## 6. Testing conventions

### 6.1 Test structure

- Tests live in each package's `tests/` directory.
- One test module per source module: `src/sahajiva/safety_toolkit/core/judge.py` → `tests/test_judge.py`.
- Test class names: `Test<Subject>` (e.g., `TestJudge`).
- Test method names describe behavior, not implementation: `test_returns_severity_for_known_action`, not `test_judge_method_2`.

### 6.2 Test categories

Use pytest markers:
- `@pytest.mark.unit` — fast, isolated, no I/O. Run on every commit.
- `@pytest.mark.integration` — touches multiple modules but no external services. Run on every PR.
- `@pytest.mark.e2e` — touches external services (LLM APIs, MCP servers). Run on main + scheduled. Skipped locally without explicit `-m e2e`.

Default `pytest` runs `unit + integration`. CI runs all three on PRs.

### 6.3 What to mock, what not to

**Don't mock:**
- The trace schema — use real schemas, even in unit tests
- The taxonomy IDs — use real ones (validation depends on it)
- Pydantic models — they're cheap

**Do mock:**
- LLM API calls (use `responses` for httpx, `pytest-httpx`, or hand-rolled fakes)
- Network calls
- File I/O at module boundary (use `tmp_path` for filesystem)
- Time (`freezegun` if needed)

**Mock at the boundary, not internally.** A unit test should mock the LLM SDK call; not the function-that-uses-the-SDK.

### 6.4 Test data

- Fixtures in `tests/fixtures/` (Python objects, factories).
- Sample data in `tests/data/` (JSONL traces, scenario files).
- Use `pytest-factoryboy` or hand-rolled factory functions for generating realistic objects.
- Don't commit real customer or PII data.

### 6.5 Coverage

- Coverage target: 85%+ per package (excluding `_internal/`, generated code, and the apps).
- Coverage required to merge a PR adding a new public API.
- Coverage tool: `coverage.py` via pytest-cov; reports in CI.

---

## 7. Documentation conventions

### 7.1 Per-package README

Every package has a `README.md` with:
- One-paragraph purpose (what + why)
- Install line (`uv add sahajiva-safety-toolkit-<package>`)
- 10-line minimum quick example
- Link to full docs at `https://docs.sahajiva.org/<package>`
- License + contribution link

### 7.2 Docstrings

Python: **Google-style docstrings**. Required for all public functions / classes / modules.

```python
def evaluate(trace: TraceEvent, judge: Judge) -> Scorecard:
    """Run a single judge over a trace and return the scorecard.

    Args:
        trace: The trace event to evaluate.
        judge: A judge implementation conforming to the Judge protocol.

    Returns:
        A Scorecard with detected actions, strategies, and severity rollup.

    Raises:
        InvalidTraceError: If the trace is malformed.
    """
```

TS: **TSDoc**, similar shape. Required for public exports.

### 7.3 Markdown content (docs site)

- Use MDX **only when interactive components are needed**. Plain `.md` otherwise — survives non-MDX-aware tools.
- Cross-references via relative paths: `[See the trace schema](../../core/trace-schema.md)`.
- Code blocks specify language (` ```python `).
- All code examples in docs **must run in CI**. Use a doctests step or extract-and-run.

---

## 8. Commit, branch, PR conventions

### 8.1 Commits

[Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body, optional>

<footer, optional>
Signed-off-by: <name> <email>     # DCO required
```

Types:
- `feat` — new feature
- `fix` — bug fix
- `docs` — documentation only
- `refactor` — code change that's neither feature nor fix
- `test` — adding or modifying tests
- `chore` — build, tooling, dependencies
- `perf` — performance improvement
- `build` — build system changes
- `ci` — CI changes

Scope = package name where applicable: `feat(core): add judge protocol`.

DCO sign-off mandatory: commit with `-s` flag.

### 8.2 Branches

- `main` — protected, always green
- `<type>/<short-description>` — feature/fix branches (e.g., `feat/judge-protocol`, `fix/trace-validation-edge-case`)
- No long-lived feature branches — rebase often, merge fast

### 8.3 PRs

- Title: same format as commit subject (one Conventional Commit if squash-merging)
- Description template required (see `.github/pull_request_template.md`)
- Description must include:
  - What changed
  - Why
  - How it was tested (or "n/a — tests added in CI")
  - What to specifically review for
- Required CI checks: type-check, lint, tests, build, license-header
- Required reviews: 1+ from project members for non-trivial PRs (>20 line changes); 0 for typo / cleanup PRs (but CI must pass)
- Squash-merge by default; merge-commit allowed for multi-commit work that should preserve history

### 8.4 Force-push policy

- No force-push to `main` or any shared branch.
- Force-push to your own PR branch is fine; reviewers will rebase locally.

---

## 9. Error handling

### 9.1 Python

Use a custom error hierarchy rooted in `sahajiva.safety_toolkit.core.errors`:

```python
# packages/core/src/sahajiva/safety_toolkit/core/errors.py
class SafetyToolkitError(Exception):
    """Base for all framework errors."""

class InvalidTraceError(SafetyToolkitError):
    """Raised when a trace fails schema validation."""

class JudgeError(SafetyToolkitError):
    """Base for judge-layer errors."""

class JudgeTimeoutError(JudgeError):
    """Raised when a judge exceeds its time budget."""
```

Rules:
- Library code raises specific errors from this hierarchy. **Never `raise Exception("...")`**.
- Library code does not log unhandled errors; it raises and lets the caller decide.
- API boundaries (FastAPI, MCP server handlers) catch the hierarchy and translate to structured responses with `error_code`, `message`, `request_id`.
- Don't catch `Exception` broadly. If you must (e.g., to log + re-raise), narrow the catch and re-raise.

### 9.2 TypeScript

- Throw `Error` subclasses for unrecoverable conditions.
- Prefer Result types (`{ ok: true, value } | { ok: false, error }`) for expected-failure paths. Recommended library: `neverthrow` if a project standardizes; otherwise hand-rolled discriminated unions.

---

## 10. Logging

### 10.1 Python

- Use stdlib `logging`. No `print()` in library code.
- Library code creates a logger with `logger = logging.getLogger(__name__)`. Doesn't configure handlers.
- Apps configure handlers at startup (one place, near `if __name__ == "__main__"` or `app.main`).
- Log levels:
  - `DEBUG` — diagnostic details for developers
  - `INFO` — normal operation milestones
  - `WARNING` — recoverable concerns
  - `ERROR` — operation failed but service continues
  - `CRITICAL` — service-level failure

### 10.2 TypeScript

- Use a structured logger (likely `pino` for backend, `console` for browser dev only).
- Same level discipline.

### 10.3 Sensitive content

- Never log PII, secrets, full prompts, or full tool args by default.
- Logging *trace* contents requires explicit caller opt-in via a config flag — and never the prod default.

---

## 11. Configuration

### 11.1 Python

- Use [`pydantic-settings`](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) for typed config from env vars.
- Validate at startup; fail fast.
- Defaults for non-secret config; secrets must come from environment, never committed.
- One `Settings` class per app, near the entry point.
- Library packages do **not** read env vars directly. They take config as constructor args.

### 11.2 TypeScript

- Validate `process.env` at the boundary using `zod` schemas.
- Same discipline: fail fast, defaults for non-secret, secrets from env only.

---

## 12. Anti-patterns specific to this codebase

| Anti-pattern | Why it's banned |
|---|---|
| Importing from another package's `_internal/` | Breaks the public API contract; couples packages |
| Hardcoding taxonomy IDs in non-core packages | Single source of truth lives in core; non-core imports the registry |
| Adapters that emit non-standard trace fields | Schema is the contract; extensions go through `sahajiva.safety_toolkit.*` namespace |
| Hand-rolled trace formats | Use OTel GenAI + extensions per `PORTFOLIO-thesis.md` |
| Adding a top-level dependency without justification | Each new dep increases attack surface, install time, and security review burden |
| Tests that hit real LLM APIs by default | Use mocks; `e2e` marker for opt-in real-call tests |
| Test data with real PII | Use synthesized fixtures only |
| Catching `Exception` broadly without re-raising | Hides bugs; defeats error hierarchy |
| Logging full trace contents at INFO | PII risk; opt-in only |
| Force-pushing to `main` or shared branches | Destroys history |
| Skipping CI with `[skip ci]` for non-trivial PRs | Verification gates exist for a reason |
| Bypassing pre-commit hooks (`--no-verify`) | Same |
| Adding a new top-level dir without updating `implementation-overview.md` | Repo map drifts |
| Submitting a PR without DCO sign-off | OSS contribution requirement |
| Using `# type: ignore` without an inline reason | Hides typing failures |

---

## 13. Agent-driven development conventions

Specific rules for AI agents working on tasks. Humans benefit too.

### 13.1 Before starting a task

1. Read the bd issue.
2. Read the linked component spec at `docs/superpowers/specs/components/<package>/<task>.md`.
3. Read the package's `overview.md`.
4. Read `CLAUDE.md` (loaded automatically; agents inherit it).
5. **Don't read other components' source code** unless your task spec explicitly requires it. Component boundaries are real.

### 13.2 During the task

- Implement to spec. Don't make architectural decisions; flag them in the bd issue if you encounter one.
- Stay within your task scope. If you discover unrelated bugs, log them as new bd issues — don't fix them silently.
- Run tests + type-check + lint locally before claiming done.

### 13.3 After the task

- Open a PR with title matching Conventional Commits format.
- PR description: what changed + why + how tested + what reviewers should focus on.
- Mark the bd issue as in_progress before opening the PR; close after merge.
- If CI fails, fix locally and push — don't open multiple PRs for the same task.

### 13.4 What agents may NOT do

- Make architectural decisions outside the task spec
- Modify files outside the task scope
- Change the trace schema, taxonomy contracts, or stack decisions
- Skip tests or type-check
- Force-push to shared branches
- Bypass DCO sign-off or pre-commit hooks
- Open PRs with red CI

---

## 14. Decision Log

| Decision | Choice | Rationale |
|---|---|---|
| File layout style (Python) | `src/` layout, namespace packages under `sahajiva.safety_toolkit.*` | Standard Python packaging hygiene; prevents shadow imports |
| PyPI naming | `sahajiva-safety-toolkit-<module>` kebab-case; import path `sahajiva.safety_toolkit.<module>` snake_case | PyPI convention; matches namespace-package import style |
| Taxonomy IDs in code | String literals + optional `Literal[...]` validation in core | Avoids cross-package enum coupling |
| Schema field naming | snake_case in Python, JSON, and OTel attributes | Consistency outweighs JS camelCase preference |
| Test markers | `unit` / `integration` / `e2e` | Standard test pyramid; e2e opt-in keeps default test suite fast |
| Coverage target | 85% per package, excluding `_internal/` and apps | Tight enough to matter, loose enough to not block real work |
| Logging | stdlib `logging` for Python; `pino` for TS backend | Standard, structured, configurable |
| Configuration | `pydantic-settings` (Python), `zod` (TS) at boundaries | Typed, fail-fast, no untyped env access |
| Error hierarchy | Custom `SafetyToolkitError` root, specific subclasses | Defines contract for error handling at API/MCP boundaries |
| Default exports (TS) | Named exports only | Better tooling support, refactor safety, no accidental renames |
| Barrel files | Avoided for internal imports | Slow type-checking, obscured dependencies |
| Branch / PR / commit | Conventional Commits + DCO + no force-push to shared | OSS standard; supports release-please |