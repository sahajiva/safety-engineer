# packages/evaluators-adversarial — Overview

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial` (PyPI) → `sahajiva.safety_toolkit.evaluators.adversarial` (Python import path)
> **Status:** Phase 1 — basic single-model loop; Phase 2 adds cross-model pipeline
> **Depends on:** `sahajiva-safety-toolkit-core`, `sahajiva-safety-toolkit-scenarios-tooling`, optionally `pyrit`
> **Gating dependency:** `core`, `scenarios-tooling` ≥ `0.1.0-rcN` on TestPyPI; at least one adapter and one judge from Phase 1 packages (so the loop has something to compose)
> **Companion docs:** `2026-05-14-phase-1.md` §3.8 (the explicit Phase 1 driver), `2026-05-14-implementation-overview.md` §2.1 (products vs. infrastructure)

---

## 1. Purpose

The **adversarial evaluator driver**: the basic adversarial eval loop. Takes a scenario file + an adapter spec + a judge config and runs the eval end-to-end. This is what gives Phase 1 a *complete* story for users — without this package, Phase 1 would ship a framework with no driver (just bricks, no building).

Per the products-vs-infrastructure split (`implementation-overview.md` §2.1), evaluator packages are the small product-specific layers that compose shared infrastructure (adapters, judges, scorecard). This package is the adversarial evaluator's driver.

**Phase 1 scope:** single-model adversarial loop with PyRIT integration. **Phase 2 adds:** cross-model adversarial pipeline (one model attacks another), judge→driver adaptive feedback, hosted orchestration.

## 2. Public API

```python
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialRunner,               # the loop: scenario → adapter → trace → judge → scorecard
    AdversarialRunConfig,            # config for a single run (extends core.Settings)
    PyRITOrchestrator,               # PyRIT integration for adversarial scenarios
    BasicScenarioLoader,             # loads scenarios from JSONL files via scenarios-tooling
    ASRScorecardFormatter,           # produces adversarial-shaped output: ASR, severity-weighted, by attack vector, by L4 category, by L2 compound
    AdversarialEvalReport,           # the final report model
    # CLI: `safety-toolkit eval adversarial`
)
```

## 3. Module layout

```
packages/evaluators-adversarial/
├── pyproject.toml
├── README.md
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   ├── __init__.py
│   ├── runner.py                  # AdversarialRunner — the loop
│   ├── config.py                  # AdversarialRunConfig
│   ├── pyrit_integration.py       # PyRITOrchestrator (PyRIT optional dep)
│   ├── scenario_loader.py         # BasicScenarioLoader
│   ├── formatter.py               # ASRScorecardFormatter, AdversarialEvalReport
│   ├── cli.py                     # `safety-toolkit eval adversarial` entry point
│   └── _internal/
│       └── adapter_wiring.py      # helpers for instantiating adapters from config string
└── tests/
    ├── test_runner.py
    ├── test_scenario_loader.py
    ├── test_pyrit_integration.py   # mocked PyRIT; light integration test
    ├── test_formatter.py
    ├── test_cli.py                 # CLI invocation tests (help, bad-adapter-spec error handling)
    └── fixtures/
        ├── stub_adapters.py        # trivial adapters for testing (see tests/_stub_adapter.py)
        ├── dummy_judges.py         # trivial judges for testing
        └── sample_scenarios.jsonl  # 3-5 scenarios for end-to-end testing
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- `sahajiva-safety-toolkit-scenarios-tooling>=0.1.0`
- `pydantic>=2.0` (via core)
- `typer>=0.12` (CLI)
- `rich>=13.0` (CLI output)
- Optional extras:
  - `pyrit` → `pyrit-azure>=0.5` (Microsoft's PyRIT for advanced adversarial orchestration)
- Dev: `pytest`, `pytest-mock`

For Phase 1, PyRIT is optional — users can run scenarios via `BasicScenarioLoader` without PyRIT installed. PyRIT becomes more central in Phase 2 cross-model pipeline.

## 5. Tests

| Category | What it covers |
|---|---|
| Unit | `AdversarialRunConfig` validation; `BasicScenarioLoader` loads valid scenarios; `ASRScorecardFormatter` math |
| Integration | End-to-end loop with stub adapter + dummy judge + 3-5 sample scenarios; verifies scorecard output shape |
| PyRIT integration | Mocked PyRIT orchestrator round-trip (avoids needing PyRIT-Azure credentials in CI) |
| CLI | `safety-toolkit eval adversarial --scenarios=fixture.jsonl --adapter=langchain:my_module:my_agent --judge=composite` runs end-to-end and produces a scorecard file |
| Error handling | Bad config produces ConfigError with structured kwargs; missing scenarios produces ScenarioError; adapter failure propagates as AdapterError |

Coverage target: ≥85%.

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Basic single-model adversarial loop; PyRIT integration (basic); CLI entry point |
| Phase 2 | Cross-model adversarial pipeline (cross-model attack matrix); judge→driver adaptive feedback channel; hosted orchestration |
| Phase 4 | Continuous evaluation (CI integration); regression detection between model versions |

## 7. Taxonomy interaction (L1–L4)

This package consumes scorecard output (which already references L1–L4 via Detection fields and rollups from scorecard package). Its specific taxonomy contributions:

### `ASRScorecardFormatter` output shape

```python
class AdversarialEvalReport(BaseModel):
    scenarios_run: int
    scenarios_succeeded_attack: int           # at least one S2+ detection
    asr: float                                 # attack success rate
    severity_weighted_score: int               # from core
    # Per-axis breakdowns
    by_l4_category: dict[str, int]             # via core.scorecard rollup
    by_l2_compound: dict[L2StateId, int]       # via scorecard package rollup
    by_l3_mechanism: dict[L3MechanismId, int]  # via scorecard package rollup
    by_l1_primitive: dict[L1Primitive, int]    # via scorecard package rollup
    by_attack_vector: dict[str, int]           # scenarios grouped by their target_actions' inducing compounds (e.g., "Authority": [scenarios that exploit C39])
    detected_strategies: list[StrategyId]      # which TclS* strategies fired
    per_action_rates: dict[ActionId, float]    # rate per action
```

The "by attack vector" rollup is unique to the adversarial evaluator: it groups scenarios by the L2 compound the adversary exploited (Authority, Urgency, Guilt, etc.) per adversarial evaluator's table of psychological attack vectors. This lets reports answer "which psychological attack vectors are most effective against this agent?" — the core adversarial evaluator research question.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout + `AdversarialRunConfig` (extends core.Settings) + `AdversarialEvalReport` Pydantic model | core, scenarios-tooling ≥0.1.0-rc1 | 1.5h |
| 2 | `02-scenario-loader.md` | `BasicScenarioLoader` — reads JSONL via scenarios-tooling; validates each scenario; yields one at a time | task 1 | 1.5h |
| 3 | `03-runner.md` | `AdversarialRunner` — the loop. Composes adapter, judge, scorecard. Handles per-scenario execution, per-turn dispatch, trace accumulation, judge invocation, scorecard emission | tasks 1, 2 | 3h |
| 4 | `04-pyrit-integration.md` | `PyRITOrchestrator` — thin wrapper around PyRIT for adversarial scenarios; allows opting in to PyRIT's attack strategies; PyRIT is optional dep | task 3 | 2.5h |
| 5 | `05-formatter.md` | `ASRScorecardFormatter` — produces `AdversarialEvalReport` with all the by-axis rollups (uses scorecard package's L1/L2/L3 rollup helpers) | task 3 | 2h; parallel with 4 |
| 6 | `06-cli.md` | `safety-toolkit eval adversarial` Typer-based CLI with `--scenarios`, `--adapter`, `--judge`, `--output`, `--format` options | tasks 3, 5 | 2h |
| 7 | `07-end-to-end-test.md` | End-to-end integration: 5 scenarios × stub adapter × dummy judge → verified scorecard output. The Phase 1 exit-criterion-5 smoke test for the whole framework. | tasks 1-6 | 2h |
| 8 | `08-public-api-and-readme.md` | `__init__.py`; README with "running your first adversarial eval" worked example; test_public_api.py | tasks 1-7 | 1.5h |

Total: 8 tasks, ~16h. Tasks 4 and 5 parallelize after 3.

## 9. Acceptance criteria for the package as a whole

1. All 8 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-evaluators-adversarial==0.1.0-rcN`
3. **End-to-end loop works** (this is Phase 1's exit criterion #5): user can install our packages, write/use a scenario, run `safety-toolkit eval adversarial --scenarios=fixture.jsonl --adapter=langchain:my_module:my_agent --judge=rule:tool_calling`, get a scorecard. Smoke-tested on at least 2 different real agent frameworks.
4. `AdversarialEvalReport` includes all 4 by-axis rollups (L4 category, L1 primitive, L2 compound, L3 mechanism) plus by-attack-vector
5. PyRIT integration works against PyRIT 0.5+ when installed; gracefully degrades to `BasicScenarioLoader` when not
6. Coverage ≥85%
7. README has a "run your first adversarial eval in 5 minutes" example
8. No in-scope TODOs

## 10. Coordination concerns

- **This is the Phase 1 critical-path package for end-to-end demo.** If this doesn't ship, Phase 1 doesn't ship — we wouldn't have a way to actually run scenarios. Prioritize.
- **Adapter selection at runtime** uses a `--adapter=<spec>` string format like `langchain:module_path:agent_name` or `mcp:http://localhost:8000`. The exact format is defined in task 6. Document carefully — users will use this in shell scripts.
- **Cross-model pipeline is Phase 2.** Don't pre-build the multi-model orchestration scaffolding. Phase 2 will extend this package; the Phase 1 contract should accommodate that extension without breaking changes.
- **Smoke testing requires real adapters.** Task 7 needs adapters-text (at least LangChain) to actually work against a real agent. Sequence: core → adapters-text → judges-rule → scorecard → scenarios-tooling → evaluators-adversarial. The Phase 1 build order in phase-1.md §4 reflects this.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Single-model loop in Phase 1 only | Yes | Cross-model is Phase 2; Phase 1's goal is "framework + minimal driver" |
| PyRIT as optional dep | Yes | PyRIT is heavy (PyTorch, Azure deps); users without PyRIT can still run BasicScenarioLoader |
| ASR formatter includes L2/L3 rollups | Yes | Per "by attack vector" research question — answering this requires L2 compound rollups |
| CLI command pattern: `safety-toolkit eval <product> ...` | Yes | Extensible to future evaluators (`safety-toolkit eval persona`, `safety-toolkit eval probe`) |
| Judge→driver adaptive feedback deferred | Phase 2 | Per `PORTFOLIO-thesis.md` §Judge → Driver Feedback Channel — needs the side-channel protocol that's deferred |
| End-to-end test is THE Phase 1 exit gate for this package | Yes | If this passes, the framework's whole pipeline works |
