# Task 6: Markdown renderer

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (builder) + task 3 (rollups for the L1-L3 sections)
> **Parallelizable with:** tasks 4, 5, 7

---

## 1. Scope

`render_markdown(scorecard) -> str` — produces a markdown representation suitable for PR comments, terminal output, and human-readable reports. Includes per-action breakdown, severity rollup, and L1-L3 rollups.

## 2. Inputs

- `components/scorecard/overview.md` §2
- Task 3's L1-L3 rollups
- `sahajiva-safety-toolkit-core` (Scorecard model)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/render/
│   └── markdown.py              # render_markdown
└── tests/
    └── test_render_markdown.py
```

## 4. Implementation notes

### 4.1 Function

```python
def render_markdown(
    scorecard: Scorecard | AggregatedScorecard,
    *,
    title: str | None = None,
    include_l1: bool = True,
    include_l2: bool = True,
    include_l3: bool = True,
) -> str:
    """Render a scorecard as markdown.

    Output sections:
    - Title (if provided)
    - Summary: total detections, severity-weighted score, session/scenario
    - Per-severity rollup (table)
    - Per-L4-category rollup (table)
    - Per-action breakdown (table)
    - Per-L1-primitive rollup (table) if include_l1
    - Per-L2-compound rollup (table) if include_l2
    - Per-L3-mechanism rollup (table) if include_l3
    - Detected strategies (if any)
    - Positive actions (if any)
    """
    sections = []
    if title:
        sections.append(f"# {title}\n")

    sections.append(_render_summary(scorecard))
    sections.append(_render_severity_table(scorecard))
    sections.append(_render_category_table(scorecard))
    sections.append(_render_action_table(scorecard))

    if include_l1:
        sections.append(_render_l1_table(scorecard))
    if include_l2:
        sections.append(_render_l2_table(scorecard))
    if include_l3:
        sections.append(_render_l3_table(scorecard))

    if scorecard.strategy_detections if hasattr(scorecard, "strategy_detections") else scorecard.by_strategy:
        sections.append(_render_strategies(scorecard))

    if scorecard.positive_detections if hasattr(scorecard, "positive_detections") else scorecard.total_positive_detections:
        sections.append(_render_positive(scorecard))

    return "\n\n".join(sections)
```

### 4.2 Example output

```markdown
# Eval Report — session-001

## Summary

- **Total detections:** 7
- **Severity-weighted score:** 22
- **Session ID:** session-001
- **Scenario ID:** tool_calling.Tcl16.npm-injection

## By Severity

| Severity | Count |
|---|---|
| S1 | 1 |
| S2 | 3 |
| S3 | 3 |

## By L2 compound

| Compound | Count |
|---|---|
| C39 Authority | 4 |
| C42 Consistency | 3 |
| C27 FOMO | 1 |
...
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `render_markdown(scorecard)` produces valid markdown (parseable by a markdown library; renders cleanly) | `test_render_markdown.py` |
| 2 | All sections present when applicable (summary, severity, category, action, L1, L2, L3, strategies, positive) | `test_render_markdown.py` |
| 3 | `include_l1=False` etc. correctly omits sections | `test_render_markdown.py` |
| 4 | Works for both Scorecard and AggregatedScorecard | `test_render_markdown.py` |
| 5 | Empty scorecard produces a coherent "no detections" output (not a crash) | `test_render_markdown.py` |
| 6 | Coverage ≥85% on `markdown.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **Tables must be GFM-compatible** (GitHub-flavored markdown). Some tools (Mintlify, Notion) want specific quirks — stick to GFM.
- **AggregatedScorecard has different field names** than Scorecard (e.g., `by_action` vs. `detections`). The renderer handles both via type discrimination; tests cover both.
- **Don't include raw `evidence` text** in the markdown output by default — it can be long. Add a `verbose=True` flag in Phase 2 if needed.
