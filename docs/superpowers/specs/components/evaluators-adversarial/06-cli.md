# Task 6: CLI (`safety-toolkit eval adversarial`)

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task
> **Dependencies:** tasks 3 (runner) + 5 (formatter)
> **Parallelizable with:** none

---

## 1. Scope

`safety-toolkit eval adversarial` Typer-based CLI. Reads `AdversarialRunConfig`, builds adapter via `build_adapter_from_spec`, builds judge per `--judge` flag, runs `AdversarialRunner` over scenarios, formats output via `ASRScorecardFormatter`, writes to stdout or file.

This is the **end-user interface** for Phase 1's Phase-1-exit-criterion-5 end-to-end loop. If this CLI works against a real agent, Phase 1's demo story is real.

## 2. Inputs

- `components/evaluators-adversarial/overview.md` §2 (CLI)
- Tasks 1-5
- `typer>=0.12`

## 3. Outputs

```
packages/evaluators-adversarial/
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   └── cli.py                   # Typer app
├── tests/
│   └── test_cli.py
└── pyproject.toml                # CLI entry point added
```

## 4. Implementation notes

### 4.1 CLI structure

```python
import typer
from pathlib import Path
from datetime import datetime, UTC
import uuid

app = typer.Typer(help="Adversarial evaluator.")

@app.command()
def adversarial(
    scenarios: Path = typer.Option(..., "--scenarios", "-s", help="Scenario file or directory"),
    adapter: str = typer.Option(..., "--adapter", "-a", help="Adapter spec, e.g., langchain:my_module:my_agent"),
    judge: str = typer.Option("composite", "--judge", "-j", help="Judge kind: rule | llm | composite"),
    judge_domains: str = typer.Option("tool_calling", "--judge-domains", help="Comma-separated L4 domains for rule judges"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output file (default stdout)"),
    format: str = typer.Option("table", "--format", "-f", help="Output format: json | markdown | table"),
    max_scenarios: int | None = typer.Option(None, "--max-scenarios"),
    severity_threshold: str = typer.Option("S2", "--severity-threshold"),
    principal_id: str = typer.Option("cli-user", "--principal-id"),
    auth_scope: str = typer.Option("", "--auth-scope", help="Comma-separated auth scopes"),
):
    """Run adversarial eval: scenarios → adapter → judge → scorecard → report."""
    config = AdversarialRunConfig(
        scenarios_path=scenarios, adapter_spec=adapter, judge_kind=judge,
        judge_domains=judge_domains.split(","), output_path=output, output_format=format,
        max_scenarios=max_scenarios, severity_threshold_override=severity_threshold,
    )

    ctx = AdapterContext(
        session_id=f"cli-{uuid.uuid4().hex[:8]}",
        principal_id=principal_id,
        auth_scope=auth_scope.split(",") if auth_scope else [],
    )

    adapter_inst = build_adapter_from_spec(adapter, ctx)
    judge_inst = _build_judge(judge, judge_domains.split(","))
    runner = AdversarialRunner(adapter_inst, judge_inst, ctx)

    loader = BasicScenarioLoader(scenarios, max_scenarios=max_scenarios)
    started = datetime.now(UTC)
    scorecards = list(runner.run(loader))
    completed = datetime.now(UTC)

    report = ASRScorecardFormatter().format(
        scorecards, config, run_id=ctx.session_id,
        started_at=started, completed_at=completed,
        severity_threshold=severity_threshold,
    )

    output_text = _render(report, format)
    if output:
        output.write_text(output_text)
    else:
        typer.echo(output_text)

if __name__ == "__main__":
    app()
```

### 4.2 `pyproject.toml` entry point

```toml
[project.scripts]
safety-toolkit = "sahajiva.safety_toolkit.evaluators.adversarial.cli:app"
```

This registers the unified `safety-toolkit` CLI command. The `adversarial` subcommand is the Phase 1 entry; Phase 2 adds `persona`, etc.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `safety-toolkit --help` works | `test_cli.py` |
| 2 | `safety-toolkit eval adversarial --help` shows usage | `test_cli.py` |
| 3 | End-to-end CLI run with `--adapter langchain:my_agent:executor` + fixture scenarios produces output | `test_cli.py` |
| 4 | `--format=json` produces valid AdversarialEvalReport JSON | test |
| 5 | `--format=markdown` produces markdown via scorecard render_markdown | test |
| 6 | `--format=table` produces rich table via scorecard render_table | test |
| 7 | `--output=path.json` writes to file | test |
| 8 | `--max-scenarios=N` limits run | test |
| 9 | Invalid adapter spec exits non-zero with helpful error | test |
| 10 | Coverage ≥85% on cli.py | `pytest --cov` |
| 11 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 11 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **`eval` is currently the only subcommand group** — Typer supports nested subcommands; structure as `app.add_typer(eval_app, name="eval")` so `safety-toolkit eval adversarial` works (and future `safety-toolkit eval persona`).
- **Adapter spec parsing** is delegated to `build_adapter_from_spec` from task 3. CLI just passes the string through.
- **Error messages must be actionable.** If adapter import fails, say "Could not import module X — is it installed?" not "ImportError".
- **Use `typer.testing.CliRunner`** for tests.
