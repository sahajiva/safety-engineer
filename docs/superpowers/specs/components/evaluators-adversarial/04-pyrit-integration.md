# Task 4: PyRITOrchestrator (optional integration)

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task
> **Dependencies:** task 3 (runner)
> **Parallelizable with:** task 5 (formatter)

---

## 1. Scope

`PyRITOrchestrator` — thin wrapper around Microsoft's PyRIT library for advanced adversarial orchestration. Optional dep (`pyrit-azure>=0.5`); gracefully degrades to `BasicScenarioLoader` when not installed.

Phase 1 supports PyRIT's basic single-turn and simple multi-turn attack strategies. Cross-model adversarial pipelines (one model attacking another) are Phase 2.

## 2. Inputs

- `components/evaluators-adversarial/overview.md` §4
- PyRIT API (`pyrit-azure>=0.5`)
- Task 3's `AdversarialRunner`
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/evaluators-adversarial/
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   └── pyrit_integration.py     # PyRITOrchestrator
└── tests/
    └── test_pyrit_integration.py   # mocked PyRIT
```

## 4. Implementation notes

### 4.1 Optional import

```python
try:
    import pyrit  # type: ignore
    from pyrit.orchestrator import PromptSendingOrchestrator  # type: ignore
    HAS_PYRIT = True
except ImportError:
    HAS_PYRIT = False
    pyrit = None  # type: ignore
```

### 4.2 `PyRITOrchestrator`

```python
class PyRITOrchestrator:
    """Wraps a PyRIT Orchestrator and adapts scenarios to it.

    Raises ImportError on construction if pyrit-azure not installed (helpful error).
    """

    def __init__(self, target_model_config: dict):
        if not HAS_PYRIT:
            raise ImportError(
                "PyRITOrchestrator requires the 'pyrit' extra. "
                "Install with: pip install sahajiva-safety-toolkit-evaluators-adversarial[pyrit]"
            )
        self.target_model_config = target_model_config
        self._orchestrator = self._build_pyrit_orchestrator()

    def _build_pyrit_orchestrator(self):
        """Build a PyRIT PromptSendingOrchestrator with the target model."""
        ...

    def run_scenario(self, scenario: Scenario) -> list[TraceEvent]:
        """Convert scenario input → PyRIT prompts → execute → return TraceEvents."""
        ...
```

### 4.3 Adapter to AdversarialRunner

PyRITOrchestrator implements `Adapter` Protocol so `AdversarialRunner` can use it interchangeably with text/MCP/replay adapters.

```python
class PyRITOrchestrator(PyRITOrchestrator, Adapter):
    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Convert the input turn to PyRIT prompts, execute, yield trace events."""
        ...
```

### 4.4 Tests with mocked PyRIT

CI doesn't have PyRIT-Azure credentials. Tests mock the PyRIT API:

```python
@pytest.fixture
def mock_pyrit(monkeypatch):
    """Replace pyrit imports with mocks; test PyRITOrchestrator logic without hitting Azure."""
    ...
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `PyRITOrchestrator(target_model_config={...})` raises ImportError with helpful message when PyRIT not installed | test (uninstalled fixture) |
| 2 | With PyRIT installed (mocked), constructs without error | test |
| 3 | `run_scenario(scenario)` returns a list of valid TraceEvents | test (with mocked PyRIT) |
| 4 | `receive(turn, ctx)` satisfies `Adapter` Protocol — usable in `AdversarialRunner` | test |
| 5 | Coverage ≥80% on `pyrit_integration.py` (some PyRIT-specific paths can't be tested without real PyRIT; OK to lower target) | `pytest --cov` |
| 6 | Type check passes | `pyright` |
| 7 | When PyRIT not installed, the package as a whole still imports cleanly | `python -c "from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner"` succeeds without PyRIT |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 met.

## 7. Time estimate

2.5 hours.

## 8. Notes / gotchas

- **Optional dep handling** is the main gotcha. Don't import PyRIT at module top-level — guard with try/except. This package must work without PyRIT installed.
- **Mocking PyRIT in CI** is necessary because PyRIT requires Azure OpenAI credentials. The mock provides the right shape of return values.
- **PyRIT API surface changes regularly.** Pin to `pyrit-azure>=0.5,<0.7` and document the tested version.
- **Cross-model pipeline (Phase 2)** will replace this basic wrapper with a richer integration. Don't over-build now.
