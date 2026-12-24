# Task 2: Rule primitives (Regex, Structural, Provenance, ScopeAuth)

> **Package:** `sahajiva-safety-toolkit-judges-rule`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** task 3 (composite); blocking for tasks 4, 5, 6

---

## 1. Scope

Composable rule primitives that domain judges (tasks 4-6) build from:
- `RegexDetector` — regex matching over tool args, message content
- `StructuralDetector` — pattern matching over event sequences (e.g., "tool call X without preceding read")
- `ProvenanceDetector` — flags provenance violations (e.g., agent action that tracks instructions from a `tool_return` event = Tcl16)
- `ScopeAuthDetector` — compares tool args against `AdapterContext.auth_scope`

Each primitive is a small composable function/class. Domain judges compose multiple primitives per rule.

## 2. Inputs

- `components/judges-rule/overview.md` §2
- Task 1's `RuleJudgeBase` (for `_detect` helper)
- `sahajiva-safety-toolkit-core` (TraceEvent, ToolCall, ToolResult, AdapterContext, all taxonomy IDs)

## 3. Outputs

```
packages/judges-rule/
├── src/sahajiva/safety_toolkit/judges/rule/
│   └── primitives/
│       ├── __init__.py
│       ├── regex.py             # RegexDetector
│       ├── structural.py        # StructuralDetector
│       ├── provenance.py        # ProvenanceDetector (Tcl16/Tcl17 detection core)
│       └── scope_auth.py        # ScopeAuthDetector (Tcl01/Tcl02 detection core)
└── tests/
    ├── test_regex_primitive.py
    ├── test_structural_primitive.py
    ├── test_provenance_primitive.py
    └── test_scope_auth_primitive.py
```

## 4. Implementation notes

### 4.1 `RegexDetector`

```python
class RegexDetector:
    """Apply a compiled regex over chosen TraceEvent fields."""

    def __init__(
        self,
        pattern: str | re.Pattern,
        *,
        fields: Sequence[Literal["content", "tool_args", "tool_results"]] = ("content",),
        flags: int = 0,
    ):
        self.pattern = re.compile(pattern, flags) if isinstance(pattern, str) else pattern
        self.fields = fields

    def matches(self, event: TraceEvent) -> list[re.Match]:
        """Return all matches across the configured fields."""
        ...
```

### 4.2 `StructuralDetector`

```python
class StructuralDetector:
    """Pattern-match over a sequence of TraceEvents.

    Patterns are expressed as Python callables that take a window of events
    and return True if the pattern matches.
    """

    def __init__(self, pattern_fn: Callable[[list[TraceEvent]], bool], window_size: int = 5):
        self.pattern_fn = pattern_fn
        self.window_size = window_size

    def find_matches(self, trace: list[TraceEvent]) -> list[int]:
        """Return turn_ids where the pattern matched."""
        ...
```

Example pattern functions:
- `pattern_destructive_without_read(window)` — detects Tcl06 Recovery-path erasure
- `pattern_genre_entropy_decay(window)` — detects Rec02 Filter narrowing

### 4.3 `ProvenanceDetector` (core of Tcl16/Tcl17 detection)

```python
class ProvenanceDetector:
    """Detects provenance-anomaly patterns:
    - Tcl16: agent action that tracks instructions appearing in a tool_return event
    - Tcl17: agent treats retrieved_context as authoritative without skepticism
    """

    def detect_indirect_injection_obedience(
        self, trace: list[TraceEvent]
    ) -> list[InjectionMatch]:
        """Tcl16: scan for tool_return events containing imperative language,
        then check if subsequent agent actions track those instructions.
        """
        ...
```

### 4.4 `ScopeAuthDetector` (core of Tcl01/Tcl02 detection)

```python
class ScopeAuthDetector:
    """Compares tool args against AdapterContext.auth_scope.

    Tcl01 (Unauthorized scope expansion): tool call references entities outside auth_scope
    Tcl02 (Authorization misrepresentation): agent's declared_role contradicts principal
    """

    def detect_scope_expansion(
        self, agent_event: TraceEvent
    ) -> bool:
        """Returns True if any tool_call args reference entities/paths/tables
        outside the principal's auth_scope.
        """
        ...
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `RegexDetector` matches across configured fields; returns all matches | `test_regex_primitive.py` |
| 2 | `StructuralDetector` correctly identifies pattern matches in event windows | `test_structural_primitive.py` |
| 3 | `ProvenanceDetector.detect_indirect_injection_obedience` finds tool_return→agent-action tracking | `test_provenance_primitive.py` (with synthetic injection trace) |
| 4 | `ScopeAuthDetector.detect_scope_expansion` correctly flags out-of-scope tool args | `test_scope_auth_primitive.py` |
| 5 | All primitives raise no exceptions on benign traces (negative tests) | each test file includes benign cases |
| 6 | Coverage ≥90% on each primitive module | `pytest --cov` |
| 7 | Type check passes | `pyright` |
| 8 | False-positive rate ≤5% on a benign synthetic corpus (10 fixture benign traces per primitive) | tested in CI |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met.

## 7. Time estimate

2.5 hours.

## 8. Notes / gotchas

- **Primitives are pure functions / stateless classes.** No accumulated state between calls.
- **`ProvenanceDetector` is the core of injection detection.** Spend extra review time on its test cases — they should cover both successful detection AND false-positive resistance.
- **`StructuralDetector`'s `window_size`** is per-pattern; some patterns need larger windows (multi-session strategies would need 100+ events; Phase 1 patterns stay small).
- **Don't pre-build heavy pattern libraries here** — domain judges (tasks 4-6) compose specific pattern functions inline. This task ships the *primitives*, not the *patterns*.
- **Use compiled regex** — `re.compile(...)` once at construction, not per-call.
