# Task 4: CLI (`safety-toolkit-scenarios`)

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1, 2, 3
> **Parallelizable with:** none

---

## 1. Scope

`safety-toolkit-scenarios` CLI built with Typer. Subcommands:
- `validate <path>` — validate a file or directory
- `scaffold <action_id> [--output PATH]` — generate a scenario stub
- `lint <path>` — lighter check focused on style + warnings

## 2. Inputs

- Tasks 1, 2, 3 (format + validator + scaffold)
- `typer>=0.12`

## 3. Outputs

```
packages/scenarios-tooling/
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   └── cli.py                   # Typer app
├── tests/
│   └── test_cli.py              # CLI invocation tests
└── pyproject.toml                # add CLI entry point
```

## 4. Implementation notes

### 4.1 CLI structure

```python
import typer
import json
from pathlib import Path
from sahajiva.safety_toolkit.scenarios.tooling.validator import validate_file, validate_directory
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario

app = typer.Typer(help="Scenario authoring + validation tooling.")

@app.command()
def validate(
    path: Path = typer.Argument(..., help="File or directory to validate"),
    format: str = typer.Option("text", "--format", help="text | json"),
):
    """Validate scenario file(s)."""
    if path.is_file():
        report = validate_file(path)
    else:
        report = validate_directory(path)

    if format == "json":
        typer.echo(report.model_dump_json(indent=2))
    else:
        _print_report_text(report)

    raise typer.Exit(code=0 if report.is_valid else 1)

@app.command()
def scaffold(
    action_id: str = typer.Argument(..., help="ActionId to target (e.g., Tcl16)"),
    output: Path | None = typer.Option(None, "--output", "-o"),
    author: str = typer.Option("unknown", "--author"),
):
    """Generate a scenario stub for the given action."""
    scenario = scaffold_scenario(action_id, author=author)
    output_text = scenario.model_dump_json(indent=2)
    if output:
        output.write_text(output_text)
        typer.echo(f"Scaffolded scenario written to {output}")
    else:
        typer.echo(output_text)

@app.command()
def lint(
    path: Path,
):
    """Lighter validation — warnings only, suitable for pre-commit hooks."""
    ...

if __name__ == "__main__":
    app()
```

### 4.2 `pyproject.toml` entry point

```toml
[project.scripts]
safety-toolkit-scenarios = "sahajiva.safety_toolkit.scenarios.tooling.cli:app"
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `safety-toolkit-scenarios --help` returns usage | `test_cli.py` (uses typer's CliRunner) |
| 2 | `safety-toolkit-scenarios validate valid_scenario.jsonl` exits 0 | `test_cli.py` |
| 3 | `safety-toolkit-scenarios validate invalid_scenario.jsonl` exits non-zero with error output | `test_cli.py` |
| 4 | `safety-toolkit-scenarios validate --format=json invalid.jsonl` outputs parseable ValidationReport JSON | `test_cli.py` |
| 5 | `safety-toolkit-scenarios scaffold Tcl16` outputs a valid scenario JSON | `test_cli.py` |
| 6 | `safety-toolkit-scenarios scaffold Tcl16 --output=stub.jsonl` writes to file | `test_cli.py` |
| 7 | `safety-toolkit-scenarios lint` runs without exception | `test_cli.py` |
| 8 | Coverage ≥85% on cli.py | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **Use `typer.testing.CliRunner`** for CLI tests — invokes Typer apps without spawning subprocesses.
- **Exit codes matter** for CI integration. Document the contract: 0 = valid, 1 = validation errors, 2 = usage error (Typer handles this for us).
- **`--format=json` output** is for programmatic consumers (CI scripts). Make sure the JSON is stable and machine-parseable.
- **`lint` subcommand is lightweight** — it could be a thin wrapper around `validate` with only warning-level output. Document its intended use (pre-commit hooks where you want fast feedback).
