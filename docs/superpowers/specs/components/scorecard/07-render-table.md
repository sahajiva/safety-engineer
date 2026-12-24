# Task 7: Rich table renderer

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (builder)
> **Parallelizable with:** tasks 3, 4, 5, 6

---

## 1. Scope

`render_table(scorecard) -> rich.Table` (or `render_table_to_console(...)` for direct printing) — renders a Scorecard using the `rich` library for CLI consumption. Pretty-printed tables for terminal display.

## 2. Inputs

- `components/scorecard/overview.md` §2
- `rich>=13.0` (from pyproject)
- `sahajiva-safety-toolkit-core` (Scorecard)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/render/
│   └── table.py                 # render_table + render_table_to_console
└── tests/
    └── test_render_table.py
```

## 4. Implementation notes

### 4.1 Functions

```python
from rich.table import Table
from rich.console import Console
from rich.panel import Panel
from rich.layout import Layout

def render_table(scorecard: Scorecard | AggregatedScorecard) -> Table:
    """Return a rich.Table with per-action detection breakdown."""
    table = Table(title="Scorecard")
    table.add_column("Action", style="cyan")
    table.add_column("Severity", style="magenta")
    table.add_column("Count", justify="right")
    table.add_column("L2 Compounds", style="green")
    table.add_column("L3 Mechanisms", style="yellow")

    ... # populate rows from scorecard
    return table

def render_table_to_console(
    scorecard: Scorecard | AggregatedScorecard,
    console: Console | None = None,
) -> None:
    """Print scorecard tables directly to a rich Console.

    Includes summary panel, severity rollup table, per-action table,
    and L1/L2/L3 rollup tables.
    """
    console = console or Console()
    console.print(_summary_panel(scorecard))
    console.print(render_table(scorecard))
    console.print(_severity_table(scorecard))
    if has_l1_data(scorecard):
        console.print(_l1_table(scorecard))
    ...
```

### 4.2 Layout

For interactive CLI consumption, group tables into a `rich.layout.Layout` so they render in panels. For piped output, render them inline.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `render_table(scorecard)` returns a `rich.Table` instance | test |
| 2 | `render_table_to_console(scorecard)` runs without exceptions | test (using Console with `record=True` to capture output) |
| 3 | Tables include columns for action, severity, count, L2 compounds, L3 mechanisms | test |
| 4 | Works for both Scorecard and AggregatedScorecard | test |
| 5 | Empty scorecard renders a "no detections" panel | test |
| 6 | Coverage ≥85% on `table.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8.

## 7. Time estimate

1 hour.

## 8. Notes / gotchas

- **Use `Console(record=True)` in tests** to capture rich output for assertions without writing to stdout.
- **Rich tables are wide.** Pre-truncate long fields (especially `evidence`) to fit reasonable terminal widths.
- **Don't import `rich` at module top-level if it's not used** — though we declared it as a required dep, lazy import in render functions keeps import time fast for users who only use JSON renderer.
- Actually, since it's required (per overview), top-level import is fine. Don't over-think this.
