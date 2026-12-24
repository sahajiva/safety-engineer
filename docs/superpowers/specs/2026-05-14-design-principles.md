# Safety Toolkit — Design Principles

> **Date:** 2026-05-14
> **Status:** v1; evolves with first 5–10 PRs and code reviews
> **Scope:** Judgment-heavy guidelines for architecture, abstraction, refactoring, backwards compatibility, error propagation, and feature growth
> **Companion docs:** `2026-05-14-conventions.md` (mechanical rules), `2026-05-14-tech-stack.md` (what we use), `CLAUDE.md` (root agent contract — next)

---

## 1. Why this doc exists

Conventions are rule-following. Design principles are taste-applying. They live in different docs because they require different cognitive modes.

Two specific failure modes this doc counter-pressures:

- **Over-engineering.** AI agents and over-eager humans add abstractions, config flags, error handlers for impossible cases, and fallbacks that mask bugs. Without explicit principles, these compound until the codebase is maintainable only by the agent that wrote it.
- **Under-engineering.** AI agents and rushing humans inline things that should be interfaces, hardcode taxonomy IDs outside core, bypass the trace schema, leak internal errors to clients, and skip the abstraction the architecture explicitly requires.

Principles below resolve both directions. Most are decisions, not opinions — they reflect concrete choices that fit *this* codebase's shape (pluggable, regulated-domain, OSS-with-extensions, agent-implementable).

---

## 2. Interface-first design

The architecture is explicitly pluggable. Every public boundary in this codebase exists to allow a future implementation we haven't written. Treat that as the rule, not the exception.

### 2.1 The rule

Every public boundary is a **Protocol** (Python) or a **type interface** (TypeScript). Implementations satisfy the protocol but never extend it.

```python
# packages/core/src/sahajiva/safety_toolkit/core/judge.py
from typing import Protocol

class Judge(Protocol):
    """A judge evaluates a trace and returns detected actions + severity."""
    def evaluate(self, trace: TraceEvent) -> Scorecard: ...
```

```python
# packages/judges-rule/src/sahajiva/safety_toolkit/judges/rule/regex_judge.py
class RegexJudge:
    """Concrete implementation. Does not inherit from Judge."""
    def evaluate(self, trace: TraceEvent) -> Scorecard:
        ...

# Type checker confirms RegexJudge satisfies the Judge protocol structurally.
```

### 2.2 Where interfaces live

The interface lives in the package that **owns the contract**, not the package that **implements** it. For our codebase:

| Interface | Lives in | Implemented in |
|---|---|---|
| `Judge` | `core` | `judges-rule`, `judges-llm`, third-party judge packages |
| `Adapter` | `core` | `adapters-text`, `adapters-mcp`, `adapters-replay`, etc. |
| `ScenarioSource` | `core` | `scenarios-tooling`, third-party scenario sources |
| `Storage` (Phase 2+) | `core` | `storage-postgres`, `storage-clickhouse`, etc. |

If a downstream package needs to depend on the implementation rather than the interface, the design is wrong.

### 2.3 Why interface-first specifically

For this codebase:
- Bundled and third-party implementations must share one interface
- Multiple adapters per modality require swap-ability
- Cross-model adversarial pipelines require swappable judges
- Reproducible results require every user to run the same code path

This is why "rule of three" doesn't apply here. We don't wait for the third implementation; we *anticipate* it because the architecture exists to enable it.

---

## 3. SOLID, applied pragmatically

Generic SOLID is too abstract to argue with and too vague to apply. Specific application to this codebase:

### 3.1 Single Responsibility

**Apply at the module and package level, not the function level.** A function can do a few related things; a module should do one thing; a package should serve one purpose.

| Has SRP | Doesn't have SRP |
|---|---|
| `judges-rule` (rule-based detection) | A package called `evaluation` containing rules + LLM judges + storage + reporting |
| `core/schema.py` (trace schema definitions) | A `core/utils.py` that grew to 600 lines |

When a package's README needs more than two sentences to explain its purpose, the package is doing too much. Split.

### 3.2 Open/Closed

**Open for extension via new modules or packages; closed for modification of public APIs.**

If adding feature X requires editing more than a couple of files in `core`, X probably belongs as a plugin (new judge, new adapter, new scenario source) rather than a core change.

### 3.3 Liskov Substitution

**Any `Judge` can replace any other `Judge` if it satisfies the protocol.** Tests of code that uses judges should pass against any conforming implementation.

If you find yourself writing code that special-cases a specific judge implementation, the protocol is missing something. Add it to the protocol; don't branch.

### 3.4 Interface Segregation

**Small, focused protocols. No god protocols.**

| Good | Bad |
|---|---|
| `Judge` (one method: `evaluate`), `StreamingJudge` (extends with deltas), `BatchJudge` (extends with batch optimization) | `JudgeWithStreamingAndBatchAndCustomLoggingAndMetrics` |

When a protocol's methods are conditionally implemented (`raise NotImplementedError`), it's two protocols.

### 3.5 Dependency Inversion

**Depend on the trace schema, not on specific adapters.** The trace schema is the high-level abstraction; adapters are low-level details that conform to it.

A judge implementation never imports an adapter. It consumes a trace; it doesn't care where the trace came from.

---

## 4. File and function size thresholds

Quantitative guardrails.

| Metric | Soft target | Hard limit | Why |
|---|---|---|---|
| File length | ≤200 lines | 400 lines (auto-warning in CI) | Above 200, ask "does this do more than one thing?" Above 400 you must split unless the task spec explicitly requires the larger size. |
| Function length | ≤50 lines | 100 lines | Above 50, the function probably has multiple responsibilities. |
| Cyclomatic complexity | ≤10 | enforced by ruff/biome | Configured in lint rules; CI fails on violations. |
| Function parameters | ≤5 | 7 | Above 5, group related params into a dataclass / type. |
| Class methods | ≤10 | 15 | Above 10 methods, the class probably does too much. |

**Sub-200-line files are also a smell.** Many tiny files with one function each is over-fragmentation. Functions that belong together belong in the same file.

When the soft limit is hit, **the question is whether the file does one thing**, not "does it have too many lines." The threshold is a forcing function for that question.

---

## 5. Refactor triggers

Refactor when one of these triggers fires. Don't refactor on a schedule.

| Trigger | Action |
|---|---|
| You can't explain what a module does in one sentence | Split. The module has multiple responsibilities. |
| Same file changed 3+ times for unrelated reasons (per `git log`) | Split. Different change-vectors mean different responsibilities. |
| Tests for one feature need to import internals of another | Decouple. The boundary is leaking. |
| You're adding `if/elif/elif` branches based on the type of input | Polymorphism. Extract a protocol; each branch becomes an implementation. |
| A new feature requires changing a "stable" interface | Escalate. This might need a redesign or a deprecation cycle. |
| Two callers of a function need slightly different behavior | Consider parameterization or split. Don't add a `mode` flag. |
| You find yourself copy-pasting code with small modifications | Extract on the second copy. (See §9 — abstract-first; we don't wait for three.) |
| A function's body has more lines than its docstring deserves | Split into named helpers. Long functions are uncommented essays. |
| A package's README needs more than two paragraphs to explain its purpose | The package is doing too much. Split. |

What's **not** a refactor trigger:
- "I felt like cleaning this up" — refactor PRs without a trigger are noise
- "The code style is different from mine" — code style is conventions, not refactoring
- "This module has been here a while" — age is not a smell

---

## 6. Backwards compatibility

Three layers, three different rules.

### 6.1 The trace schema and taxonomy IDs — **immutable forward**

The trace schema (`PORTFOLIO-thesis.md` §Trace Schema Contract) and taxonomy IDs (`Rec01`, `Tcl16`, `Adv02`, etc.) are part of the OSS contract and the customer attestation chain. **They are append-only.**

- New fields can be added (with `Required=optional`).
- New enum values can be added (with `Optional` or default fallback in consumers).
- Field names cannot be renamed.
- Field semantics cannot be changed.
- A taxonomy entity's UUID never changes. It is the permanent identity.
- A human code (`Tcl16`) may be renamed only with the owner's approval, and the retired code stays a permanent alias of the same entity, so existing files keep loading (issue #97).
- A code, current or retired, is never given to a different entity.
- Severity tier definitions (S1/S2/S3) cannot be redefined.

If we ever need to break one of these, it's a v2 schema with parallel support, not a rename. The one exception is a taxonomy code, whose identity is its UUID: see the rule above.

### 6.2 OSS package public APIs — **alpha until 1.0**

Until 1.0, every code API (Python APIs, command-line options, exporters, evaluators) is alpha: it may change in any release without a deprecation cycle. The CHANGELOG lists each breaking change, and packages carry pre-release versions. Escalation rules for core public APIs still apply. The trace schema, taxonomy IDs, severity definitions (§6.1) and configuration schemas are **not** alpha.

**From 1.0** the following applies.

`sahajiva-safety-toolkit-*` package public APIs follow semver. Breaking changes require a major version bump.

Deprecation cycle:
1. **Minor version N:** new API ships; old API marked `@deprecated` (Python `typing_extensions.deprecated`; TS TSDoc `@deprecated`)
2. Runtime warning emitted on use of old API (default at WARNING; suppressible)
3. **Minor version N+1, N+2:** old API still works, deprecation warning persists
4. **Major version N+1:** old API removed
5. CHANGELOG documents the migration path

No silent breakages between minor versions. Ever.

### 6.3 Internal APIs — **fair game**

Anything in `_internal/`, anything not exported from `__init__.py`, can change at any time. Don't import these from outside the package; if you do, you've forfeited stability.

This is the contract that lets us ship aggressively without breaking customers: **data contracts are stable now, the public code surface becomes stable at 1.0, and everything else is malleable.**

---

## 7. Switching implementations

The whole point of the pluggable architecture is that switching implementations is cheap.

### 7.1 The rule

Every layer goes behind a protocol. Wiring happens at app boundaries via dependency injection — not via module-level globals or import-time singletons.

```python
# packages/core/src/sahajiva/safety_toolkit/core/runner.py
def run_evaluation(
    scenarios: ScenarioSource,
    adapter: Adapter,
    judge: Judge,
    storage: Storage,
) -> EvaluationReport:
    """Pure function over its dependencies. No globals."""
    ...

# apps/cli/src/safety_toolkit_cli/main.py
def main():
    # Wiring lives at the app boundary, not in the library.
    scenarios = load_scenarios(config.scenario_source)
    adapter = build_adapter(config.adapter_kind)
    judge = build_judge(config.judge_kind)
    storage = build_storage(config.storage_kind)
    report = run_evaluation(scenarios, adapter, judge, storage)
```

### 7.2 What this enables

- Tests against the protocol with fakes, not against the real LLM
- Customer-specific adapters injected without forking
- A/B comparing judge implementations without redeploying
- Replacing storage backends (Postgres → Clickhouse → S3 + parquet) over time

### 7.3 Anti-pattern

Don't make a "configuration" mechanism that picks implementations via string config:

```python
# don't
def get_judge(name: str) -> Judge:
    if name == "rule":
        from sahajiva.safety_toolkit.judges.rule import RegexJudge
        return RegexJudge()
    elif name == "llm":
        from sahajiva.safety_toolkit.judges.llm import LLMJudge
        return LLMJudge()
    ...
```

This couples core to all implementations. Instead, the app's wiring layer imports the specific implementation and constructs it. Core never knows about specific implementations.

---

## 8. Adding features without bloat

### 8.1 The rule

New features go in **new modules or new packages**, not by extending existing ones. If a new feature requires editing more than a couple of files in core, the design is wrong — the feature should be a plugin.

### 8.2 The taxonomy + schema is the extension contract

This is the gift our architecture gives us:

- Adding a new agent domain → new L4 file + new adapter, no core change
- Adding a new judging strategy → new package implementing `Judge`, no core change
- Adding a new scenario source → new package implementing `ScenarioSource`, no core change
- Adding a new modality → new adapter subclass + schema field (already reserved as `content_modality`), no core change
- Adding a new compliance regulation → new mapping doc + new report template, no judging change

Use the contract. If a feature can't be added through it, *that's the design discussion*, not "how do I shoehorn this into core."

### 8.3 Anti-patterns

| Anti-pattern | What to do instead |
|---|---|
| Adding `if config.feature_x_enabled` branches throughout core | Make feature X a plugin/adapter; wire at app boundary |
| Adding a `mode: str` parameter to a public function with growing if/elif | Polymorphism; each mode becomes a separate function or implementation |
| Editing `core/schema.py` to add a non-essential field | Use `sahajiva.safety_toolkit.*` extension namespace if it's meta; or argue for a real schema addition with a decision-log entry |
| Forking a package to add behavior | The package's interface is the wrong shape; fix the interface or add a new package |

---

## 9. Composition over inheritance, config-driven behavior

The architecture is built from small composable units behind protocols, with configuration deciding how they're composed for a given deployment. This is how the same code serves a healthcare-triage evaluation, a fintech-advisory evaluation, and a tool-calling adversarial evaluation without forking.

### 9.1 Composition over inheritance

| Build behavior by | Not by |
|---|---|
| Combining small focused units into pipelines | Subclassing a base class to override |
| Wrapping with middleware / decorators | Adding hooks to a base class |
| Composing protocols ("`StreamingAdapter` is an `Adapter` that also produces deltas") | Deep inheritance hierarchies |

Inheritance is for **type relationships** (`InvalidTraceError(SafetyToolkitError)`). Composition is for **capabilities** ("evaluation pipeline has-a judge, has-a scenario source, has-a storage").

Concrete examples in this codebase:

| Layer | Composition pattern |
|---|---|
| Judges | A `CompositeJudge` runs a list of sub-judges; each sub-judge is itself a `Judge`. Composite, parallel, fallback, first-match strategies all implement the same protocol. |
| Adapters | A streaming adapter wraps a base adapter; a redaction adapter wraps any adapter and scrubs PII before emit; both are `Adapter`. |
| Scorecard | An aggregator composes per-action detectors; the composition is data, not code. |
| Evaluation pipeline | scenario source → adapter → trace → judge → scorecard. Each stage is swappable; the pipeline is the composition. |
| Reports | Report = ordered composition of evidence collectors, redactors, and renderers. |

Inheritance is allowed for narrow type relationships (error hierarchies, schema discriminated unions). The public composition surface is always via protocols and combinators.

### 9.2 Config-driven behavior

Code provides the building blocks. **Configuration decides which blocks get used and how they're wired.**

In this codebase, configuration drives:

| Config type | What it controls |
|---|---|
| **Evaluation policy** | Which L4 actions are scored, severity overrides per deployment, excluded actions, required positive actions |
| **Scenario selection** | Which scenarios run for which domain / regulation / customer engagement |
| **Judge composition** | Which judges apply, in what order, with what budgets |
| **Adapter wiring** | Which adapter for which agent type (text SDK / MCP / replay / Audio Test Rig) |
| **Compliance mapping** | Regulation → required L4 actions → required evidence shape |
| **Annotator panel routing** | Which panel reviews which scenarios (clinical → MD panel, financial → CFA panel) |
| **Scorecard rollup rules** | How per-action detections aggregate into category scores and severity-weighted totals |

### 9.3 Rules

- **Code defines logic; config defines composition.** Logic in YAML is a smell; composition in code is also a smell.
- **All config is typed and validated at load time.** `pydantic-settings` for Python; `zod` for TypeScript. Fail-fast on bad config — never default-and-shrug.
- **Defaults in code; overrides in config.** A library ships sensible defaults so the config file can be empty for the common case.
- **No code execution from config strings.** No dynamic code evaluation, no `!!python` tags, no template languages that resolve to executable code. Config is data.
- **No environment-variable-only behavior config.** Env vars are for secrets and deploy-target identity; behavior decisions live in YAML/JSON.
- **OSS repo ships public defaults; customer config lives in their deployment.** Don't accept customer-specific config files into the OSS repo.
- **Config schemas are stable.** Like the trace schema (§6.1), the config schema is part of the contract — additions OK, breaking changes require deprecation cycle.

### 9.4 Practical example

Code defines the building blocks:

```python
# packages/core/src/sahajiva/safety_toolkit/core/judge_composition.py
class CompositeJudge:
    def __init__(self, judges: list[Judge], strategy: CompositionStrategy):
        ...

class ParallelStrategy: ...
class FallbackStrategy: ...
class FirstMatchStrategy: ...
```

A wiring layer interprets config and composes:

```python
# apps/cli/src/safety_toolkit_cli/wiring.py
def build_judge(config: JudgeConfig) -> Judge:
    sub_judges = [build_judge(j) for j in config.judges]
    strategy = STRATEGIES[config.strategy]
    return CompositeJudge(sub_judges, strategy)
```

Customer config (YAML) drives behavior:

```yaml
judge:
  strategy: parallel
  judges:
    - kind: rule_based
      rules_file: ./org_rules.yml
    - kind: llm
      model: claude-sonnet-4
      timeout_ms: 5000
    - kind: clinical_advisory   # provided by a plugin package
      annotator_panel: clinical
```

Same code serves any deployment. Customer-specific behavior is config + plugins, not a fork.

### 9.5 Anti-patterns

| Anti-pattern | What to do instead |
|---|---|
| Subclassing to add a behavior variant | Compose: `CompositeJudge([base, addon], strategy)` |
| Deep inheritance (>2 levels) | Flatten: extract the shared logic into a composable helper |
| `if customer_id == "acme": <special path>` | Customer-specific behavior is config, not branches in code |
| `mode: str` parameter that branches into wildly different behaviors | Each mode is a separate implementation; config picks |
| Hardcoded pipeline steps inside a class | Pipeline is a list of stages built from config |
| Config that requires source changes to add a new value | Config schema is the contract; new values must be supported by the code |
| YAML with embedded Python expressions or dynamic code strings | Config is data; if you need logic, write a plugin |
| Magic env vars (`SAFETY_TOOLKIT_BEHAVIOR=...`) | Config files; env vars only for secrets and deploy identity |
| Static lists of "supported customers" or "supported judges" hardcoded in core | Plugin discovery via entry points; config picks the plugin |

### 9.6 Why this matters specifically here

- **Extensions without forks.** The framework provides composable units; extensions add config + plugin packages.
- **One code path.** Every deployment runs the same evaluation code. Differences are config + plugin packages.
- **Multi-domain support.** Healthcare advisory, fintech advisory, recommendation, tool-calling — same composition primitives, different configs.
- **Reproducibility.** A report includes the exact config used. Reproducing an evaluation = same code + same config + same data corpus. The reproducibility manifest hashes the config.
- **Annotator routing.** Domain-expert annotators are scarce; routing scenarios to the right panel is config, not branches in code. Adding a panel is one config change + one plugin.

---

## 10. Abstract-first design

**Abstract from the first use case. The architecture explicitly anticipates multiple implementations.**

This reverses the common "rule of three" / "wait until you have three concrete cases before abstracting." That rule fits codebases where pluggability is an emergent need. Ours is different: pluggability is a stated design goal. Waiting for three concrete cases means the third case has to retrofit two existing implementations into a contract neither was designed for.

### 9.1 When abstract-first works (= for this codebase)

- The interface is constrained by an external contract (taxonomy + trace schema + OTel GenAI)
- We anticipate ≥2 implementations even if only 1 exists today
- Tests are easier to write against a small interface than a concrete implementation
- Other teams (OSS contributors, downstream users) need to drop in their own implementations

For any new public-API addition in this codebase, default to: **define the protocol first, write the first implementation second, expect the second implementation within a few months.**

### 9.2 When abstract-first doesn't apply

- Internal helpers used in exactly one place — keep concrete in `_internal/`
- Pure data transforms with no realistic swap potential — keep concrete
- One-off scripts or migrations — don't abstract
- Test fixtures and conftest helpers — don't abstract

The discipline isn't "always abstract"; it's "abstract whenever the architecture's pluggability story applies."

### 9.3 Practical pattern

```python
# 1. Write the protocol first (5 lines)
class Storage(Protocol):
    def write_trace(self, trace: TraceEvent) -> None: ...
    def read_traces(self, query: TraceQuery) -> Iterable[TraceEvent]: ...

# 2. Write the first implementation against the protocol (50–200 lines)
class PostgresStorage:
    def __init__(self, conn_string: str): ...
    def write_trace(self, trace: TraceEvent) -> None: ...
    def read_traces(self, query: TraceQuery) -> Iterable[TraceEvent]: ...

# 3. Tests target the protocol; can run against any implementation
def test_storage_writes_and_reads(storage: Storage):
    ...
```

The protocol-first cost: ~5 minutes per interface, plus the discipline to think about it. The payoff: every subsequent implementation is a quick add.

### 9.4 Distinguishing abstraction from over-engineering

**Abstract-first ≠ adding speculative complexity.**

What's appropriate:
- Defining a 1-method `Judge` protocol with a clear signature
- Putting it in `core` so multiple packages can implement it
- Writing the first implementation as a normal class

What's over-engineering:
- Adding a `JudgeFactory` because "we might need factories someday"
- Adding lifecycle hooks (`on_judge_start`, `on_judge_complete`) without a concrete need
- Adding configuration enums for behaviors that don't exist
- Building a plugin discovery system before there are plugins to discover

The principle: **abstract the interface; don't speculate about the surrounding machinery.**

---

## 11. Intelligent error propagation

Errors flow through layers. Each layer translates them appropriately.

### 10.1 The layered model

| Layer | What errors look like |
|---|---|
| Internal (library code) | Rich, specific, with full context: `TraceValidationError("trace at session_id=X turn_id=Y has provenance_tag='foo' which is not in the enum")` |
| Adapter / SDK boundary | Library errors propagate; consumers can catch the specific subclass |
| API / MCP server boundary | Translate to client-facing structured errors with `error_code`, `message`, `request_id`, `retryable`, `details_url` |
| End-user UI / CLI | Plain-language explanation + action ("Your trace has an unknown provenance_tag value. See https://docs.sahajiva.org/errors/E1042") |

Each layer adds context, removes internals, and adjusts verbosity for the audience.

### 10.2 Internal errors

Use the custom hierarchy from `core.errors` (defined in conventions.md §9):

```python
raise TraceValidationError(
    "Invalid provenance_tag",
    field="provenance_tag",
    value=event.provenance_tag,
    session_id=event.session_id,
    turn_id=event.turn_id,
)
```

Rules:
- Specific subclass, not generic `Exception`
- Structured fields (not just a stringified message) — accessible programmatically
- Include the data needed to debug (IDs, field names, observed values)
- Don't include secrets, full prompts, full tool args (logging rules apply)

### 10.3 Boundary translation (API / MCP / SDK)

The boundary catches the internal hierarchy and translates:

```json
{
  "error_code": "E1042",
  "message": "Invalid provenance_tag in trace event",
  "request_id": "req_2026_05_14_abc123",
  "retryable": false,
  "details_url": "https://docs.sahajiva.org/errors/E1042",
  "details": {
    "field": "provenance_tag",
    "session_id": "sess_abc",
    "turn_id": 7
  }
}
```

Rules at the boundary:
- **Always** include `error_code`, `message`, `request_id`, `retryable`
- **Never** include internal stack traces in the response body
- **Always** log the full internal error server-side, indexed by `request_id`
- **Always** include `details_url` linking to a docs page that explains the error and what to do
- Translate `XXXError` subclass → `error_code` via a static mapping (so client code can pattern-match)

### 10.4 Categorization for clients

Clients need to know how to react. Every error carries:

| Category | Examples | Client response |
|---|---|---|
| **transient** | rate limit, timeout, upstream LLM 5xx | retry with backoff |
| **permanent** | invalid input, auth failure, schema violation | don't retry; surface to user |
| **degraded** | partial result, judge timed out but rules ran | accept partial; flag in scorecard |

The `retryable` boolean is the simplest version of this. If we need more nuance, we add a `category` field; we don't overload the message string.

### 10.5 What never happens

- **Silent swallowing.** No `except: pass`. No `except SomeError: return None` without logging the error and a clear reason.
- **Stack-trace leaking.** Raw Python tracebacks must never reach a client over an API or MCP transport.
- **Partial-success masquerading as success.** If the judge timed out but the trace was processed, the response says so explicitly (`status: "partial"` + reasons). Clients shouldn't have to guess.
- **Generic 500s.** Every server error returns at least an `error_code` + `request_id`. "Internal Server Error" with no further info is debt.
- **Mismatched error codes.** Once an `error_code` is published in docs, it's stable. Renaming or repurposing breaks integrators. (See §6.1 — same forward-immutability rule.)

### 10.6 CLI errors

CLIs follow the same logic, with a few extras:

- Exit codes: `0` = success, `1` = generic failure, `2` = invalid usage, `3+` = specific failure modes (documented per CLI)
- Errors to stderr; output to stdout — never mixed
- `--verbose` / `-v` prints the internal stack trace; default omits it
- Always print `error_code` and a docs link for failure modes

### 10.7 OSS framework errors specifically

The OSS framework's audience is developers integrating our library into their agents. Their errors should help self-diagnose:

```python
# good
raise InvalidAdapterError(
    "Adapter did not emit required field 'provenance_tag'. "
    "All adapters must populate provenance_tag for every trace event. "
    "See https://docs.sahajiva.org/adapters/contract for the full schema."
)

# bad
raise ValueError("missing field")
```

The cost difference between the two is one minute. The maintenance and support cost difference is enormous.

---

## 12. Dependency hygiene

Every new top-level dependency costs:
- Security review (CVE surface)
- License review (Apache 2.0 compatibility)
- Install time (matters for OSS users running `pip install`)
- Attack surface (supply chain)
- Mental load (one more thing to keep updated)

### 11.1 Hierarchy of preference

1. **Stdlib** — always first choice
2. **Existing dependency** — if we already depend on it, use what's already there
3. **Well-maintained, popular, typed third-party** — explicitly approved in the PR
4. **Implement it ourselves** — for trivial functionality (≤50 lines)

### 11.2 Justification required

Every new dependency requires a paragraph in the PR description:
- What it does
- Why an existing dependency or stdlib won't work
- Maintenance status (last release, open issues, top maintainers)
- License (must be Apache 2.0-compatible: MIT, Apache 2.0, BSD, ISC are fine; GPL/AGPL are not)

### 11.3 Banned dependency patterns

- Single-function packages (`is-odd`, `left-pad`-class) — implement inline
- Packages whose only maintainer is an individual with no co-maintainers (security risk)
- Packages with no type stubs (Python: must have type hints; TS: must have `.d.ts`)

---

## 13. Code review heuristics

What every reviewer asks. Agents reviewing other agents' PRs use the same checklist.

| Question | If "no" |
|---|---|
| Does this file do one thing? | Split it before merging |
| Is the public API minimal? | Move things behind `_internal/` |
| Does the change respect package boundaries (no cross-package internal imports)? | Block merge |
| Are tests at the right level (unit for unit logic; integration where required)? | Adjust |
| Does it add a new dependency? If yes, is it justified in the PR description? | Block merge until justified |
| Does it touch the trace schema, taxonomy, or core public API? If yes, does it have a decision-log entry? | Block merge until logged |
| Is the change reversible if it turns out wrong? | Flag for explicit owner approval |
| Does it bypass a verification gate (skipping CI, force-pushing)? | Block merge |
| Does the PR description explain *why*, not just *what*? | Request rewrite |

---

## 14. AI-agent-specific guardrails

Agents have characteristic biases. These rules counter them.

### 13.1 Things agents over-do

| Bias | Counter-rule |
|---|---|
| Over-abstraction beyond the architecture's needs | Define one protocol per architectural boundary; don't add factory + lifecycle hooks + config enums "just in case." Per §10.4, abstract the interface, not the surrounding machinery. |
| Over-documentation | No docstring on self-explanatory functions. Don't document parameter types — the type system already does. |
| Error handling for impossible cases | Trust internal contracts. If a function takes `TraceEvent`, don't validate that `trace.session_id` exists — the schema guarantees it. Validation lives at boundaries. |
| Fallbacks that mask bugs | If a judge can't run, raise — don't return a fake scorecard. |
| Adding config flags for hypothetical futures | Don't. Add a flag when there's a real second behavior, not before. |

### 13.2 Things agents under-do

| Bias | Counter-rule |
|---|---|
| Inlining things that should be abstractions | Per §9: protocol-first when the architecture calls for it |
| Hardcoding taxonomy IDs outside core | Import from core's typed registry |
| Bypassing the trace schema | Always emit through the schema; extensions go through `sahajiva.safety_toolkit.*` namespace |
| Catching `Exception` broadly | Catch specific subclasses from `core.errors`; if you need to log + re-raise, use the specific class |
| Skipping the deprecation cycle | If you change a public API, make it additive or follow the cycle in §6.2 |

### 13.3 Specific rule for agents

When in doubt between "do less" and "do more," **do less and flag the missing thing in the bd issue.** It's easier to add what's missing than to remove what's overengineered.

---

## 15. Smell catalog

Named smells. When a reviewer or agent recognizes one, it's a refactor trigger.

### 14.1 General smells

| Smell | What it looks like | Refactor |
|---|---|---|
| **God module** | One file/class doing many unrelated things | Split into focused modules per concern |
| **Shotgun surgery** | A simple change requires editing many files in many packages | Boundary is wrong; consolidate |
| **Feature envy** | A function in module A spends most of its time using module B's data | Move the function to module B |
| **Primitive obsession** | Using `str`, `int`, `dict` for things that have structure (e.g., `session_id: str` everywhere) | Introduce a typed alias or NewType |
| **Long parameter list** | More than 5 parameters | Group into a dataclass / Pydantic model |
| **Ad-hoc enum via strings** | Branching on `if status == "ok": ... elif status == "fail": ...` | Use Enum or Literal type |
| **Stringly-typed APIs** | API takes a string config key and switches on it internally | Pass the resolved object instead of the key |

### 14.2 Codebase-specific smells

| Smell | Why it's bad here | Detection |
|---|---|---|
| **Trace schema bypass** | Adapter emits non-standard fields directly | Lint rule rejects fields not in the schema or `sahajiva.safety_toolkit.*` extensions |
| **Cross-package internal import** | Importing from another package's `_internal/` | Lint rule blocks |
| **Hardcoded taxonomy ID outside core** | `if action_id == "Rec01"` in a non-core module | Lint rule warns; prefer `core.taxonomy.Rec01` |
| **Implementation imported instead of interface** | A consumer imports `RegexJudge` rather than depending on `Judge` | Code review catches; manifest as test brittleness |
| **Module-level singleton** | A library package exports a configured global instance | Wiring belongs at app boundary |
| **Missing `error_code`** | Error returned to client without a stable code | Lint rule rejects boundary handlers without `error_code` |
| **Catching `Exception` broadly without re-raising** | `except Exception: pass` or `except Exception as e: log(e)` and continue | Lint rule warns |
| **Doctest-incompatible code example in docs** | Example in a README that doesn't actually run | CI doctest step catches |
| **Over-broad public API** | Many things exported from `__init__.py` that consumers don't use | Code review catches; exporting fewer things is always safer |
| **Schema field added without OTel mapping** | New `sahajiva.safety_toolkit.*` field without documenting how it maps to OTel attributes | Decision-log entry required |

---

## 16. Decision Log

| Decision | Choice | Rationale |
|---|---|---|
| Abstraction timing | Abstract-first (§10), reversing the common "rule of three" | Architecture is explicitly pluggable; waiting for the third concrete case forces retrofit |
| Composition vs. inheritance | Composition with protocols + combinators; inheritance only for narrow type relationships | Pluggable architecture requires capability composition, not type-hierarchy extension |
| Behavior parameterization | Config-driven (§9.2); code defines logic, config defines composition | Same code serves all deployments; customer-specific behavior is config + plugins, not forks |
| Config schema stability | Config schemas treated like API contracts — additions OK, breaking changes need deprecation cycle | Customer attestations and audit reproducibility depend on stable config |
| File-size soft target | 200 lines per file (400 hard); ≤50 line functions preferred | Forcing function for "does this file do one thing?" without being overly prescriptive |
| Refactor cadence | Trigger-driven (§5), not schedule-driven | Refactor PRs without a trigger are noise |
| Backwards compatibility tiers | Trace schema + taxonomy IDs immutable forward; OSS code APIs alpha until 1.0, then deprecation-cycle-bound; internal APIs fair game | Aggressive shipping without breaking customers |
| Wiring location | At app boundaries (CLI, API, MCP server entry points), not via module-level globals | Keeps libraries pure; enables testing and swapping |
| Error model | Layered hierarchy with rich internal errors and structured boundary errors (§10) | Helps users self-diagnose; preserves request_id traceability |
| Forbid silent error swallowing | Yes (no `except: pass`) | Hides bugs; defeats error hierarchy |
| `error_code` stability | `error_code` strings are stable like API names — never renamed | Integrators pattern-match on them |
| Dependency review | Required justification in PR description for every new dep | Security + license + install + attack surface |
| AI-agent-specific guardrails | Explicit list of over-do and under-do biases (§13) | Counters characteristic agent failure modes |
| Smell catalog | Both general and codebase-specific (§14) | Lets reviewers pattern-match instead of re-deriving |