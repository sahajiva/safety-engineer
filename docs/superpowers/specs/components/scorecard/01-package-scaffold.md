# Task 1: Package scaffold + SessionScorecardBuilder skeleton

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/scorecard/` skeleton + `SessionScorecardBuilder` skeleton (full implementation in task 2). Dependencies installed; package builds and installs in a clean venv.

## 2. Inputs

- `components/scorecard/overview.md`
- `sahajiva-safety-toolkit-core` (Detection, Scorecard, taxonomy IDs, rollup primitives)
- `2026-05-14-conventions.md` §3, §11

## 3. Outputs

```
packages/scorecard/
├── pyproject.toml
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/scorecard/
│   ├── __init__.py
│   └── builder.py               # SessionScorecardBuilder skeleton (full impl task 2)
└── tests/
    ├── conftest.py
    └── test_builder_skeleton.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-scorecard`
- Required: `sahajiva-safety-toolkit-core>=0.1.0`, `rich>=13.0` (for table renderer in task 7)
- Dev: `pytest`

### 4.2 `SessionScorecardBuilder` skeleton

```python
class SessionScorecardBuilder:
    """Accumulates Detections during a session, emits a Scorecard at end.

    Full implementation in task 2; this task ships the skeleton + constructor.
    """
    def __init__(self, session_id: str, scenario_id: str | None = None):
        self.session_id = session_id
        self.scenario_id = scenario_id
        self._detections: list[Detection] = []
        self._positive: list[PositiveActionDetection] = []
        self._strategy: list[StrategyDetection] = []

    def add_detection(self, detection: Detection) -> None:
        # full impl task 2
        raise NotImplementedError("Implemented in task 2 — tracked in se-xxxxxx")

    def build(self) -> Scorecard:
        # full impl task 2
        raise NotImplementedError("Implemented in task 2 — tracked in se-xxxxxx")
```

Per DoD §8.4 — `NotImplementedError` with explicit phase marker is acceptable here because task 2 replaces it in the next PR.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; deps set | `uv build` |
| 2 | Package installable in clean venv | `pip install` |
| 3 | `from sahajiva.safety_toolkit.scorecard import SessionScorecardBuilder` works | REPL |
| 4 | `SessionScorecardBuilder(session_id="x")` constructs without error | test |
| 5 | `add_detection` / `build` raise `NotImplementedError` with explicit marker pointing to task 2 bd issue | test |
| 6 | Type check passes | `pyright` |
| 7 | Coverage ≥85% on `builder.py` (skeleton; coverage caught up in task 2) | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. **EXCEPTION:** task-2-pending NotImplementedError in `add_detection` and `build` are permitted only here with explicit markers.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **NotImplementedError-with-marker exception** is documented in PR description. Reviewers know task 2 removes these.
- **`rich` dependency** is for task 7's table renderer; included early so version is locked across the package.
