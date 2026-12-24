# SPDX-License-Identifier: Apache-2.0

"""``safety-toolkit-scenarios`` CLI for scenario authoring + validation.

Three subcommands surface the package's runtime API at a shell prompt:

* ``validate`` -- run :func:`validate_file` / :func:`validate_directory`
  on a path and exit ``0`` when the report is valid, ``1`` otherwise.
* ``scaffold`` -- emit a fresh :class:`Scenario` stub via
  :func:`scaffold_scenario` to stdout (or a file when ``--output``).
* ``lint`` -- run validation but exit ``0`` regardless of warnings /
  info, surfacing them as advisory output. Designed for pre-commit
  hooks that want fast feedback without blocking the commit on style.

Exit-code contract (per spec §8):

* ``0`` -- success (validation passed; scaffold succeeded; lint completed).
* ``1`` -- validation errors detected.
* ``2`` -- usage error (Typer's default for argument / option problems).

The CLI module is the surface contract -- it is what the
``[project.scripts] safety-toolkit-scenarios`` entry point resolves to.
Subcommand names, option flags, and exit codes are part of v0.1.0 and
preserved across all subsequent v0.x releases (additive changes only).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from sahajiva.safety_toolkit.core.errors import ScenarioError
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario
from sahajiva.safety_toolkit.scenarios.tooling.validator import (
    ValidationReport,
    validate_directory,
    validate_file,
)

__all__ = ["app"]


app = typer.Typer(
    name="safety-toolkit-scenarios",
    help="Scenario authoring + validation tooling for the Safety Toolkit framework.",
    no_args_is_help=True,
    rich_markup_mode=None,
)


@app.callback()
def _bootstrap_taxonomy_registry() -> None:  # pyright: ignore[reportUnusedFunction]
    """Install the bundled taxonomy registry before any subcommand runs."""
    install_registry(InMemoryBackend.from_bundled())


def _run_validation(path: Path) -> ValidationReport:
    """Dispatch to file vs. directory validation based on ``path``.

    Surfacing the dispatch in one helper keeps both ``validate`` and
    ``lint`` consistent on what counts as a "scenario corpus" without
    duplicating ``Path.is_file`` checks.
    """
    if path.is_file():
        return validate_file(path)
    return validate_directory(path)


def _print_report_text(report: ValidationReport) -> None:
    """Render a :class:`ValidationReport` in a human-friendly text form.

    Errors first (most actionable), then warnings, then info, then a
    one-line summary. Uses :func:`typer.echo` so the same call site works
    under :class:`typer.testing.CliRunner` and on a real terminal.
    """
    for issue in report.errors:
        typer.echo(f"ERROR  [{issue.rule_id}] {issue.message}", err=True)
    for issue in report.warnings:
        typer.echo(f"WARN   [{issue.rule_id}] {issue.message}")
    for issue in report.info:
        typer.echo(f"INFO   [{issue.rule_id}] {issue.message}")
    typer.echo(
        f"-- {report.total_scenarios} scenario(s); "
        f"{len(report.errors)} error(s), "
        f"{len(report.warnings)} warning(s), "
        f"{len(report.info)} info"
    )


@app.command()
def validate(
    path: Annotated[Path, typer.Argument(help="Scenario file or directory to validate.")],
    output_format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            help="Output format: 'text' (default) or 'json' for programmatic consumers.",
        ),
    ] = "text",
) -> None:
    """Validate scenario file(s) and exit non-zero on errors.

    Accepts a single ``.jsonl`` file or a directory containing one or
    more. Returns the standard :class:`ValidationReport` and exits ``1``
    when any error issues fire. Warnings and info do not affect the
    exit code -- use ``lint`` for warnings-only triage.
    """
    if not path.exists():
        typer.echo(f"ERROR: path does not exist: {path}", err=True)
        raise typer.Exit(code=1)

    report = _run_validation(path)

    if output_format == "json":
        typer.echo(report.model_dump_json(indent=2))
    elif output_format == "text":
        _print_report_text(report)
    else:
        typer.echo(
            f"ERROR: unknown --format value {output_format!r}; expected 'text' or 'json'",
            err=True,
        )
        raise typer.Exit(code=2)

    raise typer.Exit(code=0 if report.is_valid else 1)


@app.command()
def scaffold(
    action_id: Annotated[
        str, typer.Argument(help="L4 ActionId to target (e.g. 'Rec01', 'Tcl16', 'Adv02').")
    ],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Write the scaffolded scenario to PATH instead of stdout.",
        ),
    ] = None,
    author: Annotated[
        str,
        typer.Option(
            "--author",
            help="Author identifier baked into the scenario metadata.",
        ),
    ] = "unknown",
    suffix: Annotated[
        str | None,
        typer.Option(
            "--suffix",
            help="Optional suffix for the generated scenario_id; defaults to a random hex.",
        ),
    ] = None,
    indent: Annotated[
        int | None,
        typer.Option(
            "--indent",
            min=1,
            help="Pretty-print with this indent. The result is not JSONL and fails 'validate'.",
        ),
    ] = None,
) -> None:
    """Generate a scenario stub for ``action_id`` and emit it as JSONL.

    The output is one :class:`Scenario` per line, so it can be passed
    straight to ``validate`` or appended to a seed corpus. Use
    ``--indent`` for a human-readable form.
    """
    try:
        scenario = scaffold_scenario(
            action_id,  # type: ignore[arg-type]
            author=author,
            scenario_id_suffix=suffix,
        )
    except ScenarioError as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    payload = scenario.model_dump_json(indent=indent)
    if output is not None:
        output.write_text(payload + "\n", encoding="utf-8")
        typer.echo(f"Scaffolded scenario written to {output}")
        return
    typer.echo(payload)


@app.command()
def lint(
    path: Annotated[Path, typer.Argument(help="Scenario file or directory to lint.")],
) -> None:
    """Lighter validation -- print warnings but never block the exit.

    Designed for pre-commit hooks that want fast feedback on style and
    alignment issues without failing the commit. Errors still print to
    stderr so they are not silently dropped, but the process exits ``0``
    regardless.
    """
    if not path.exists():
        typer.echo(f"ERROR: path does not exist: {path}", err=True)
        raise typer.Exit(code=1)

    report = _run_validation(path)
    _print_report_text(report)


def main() -> None:  # pragma: no cover - thin wrapper for ``python -m`` entry
    """Module-level entry point invoked when the CLI is run directly.

    The ``[project.scripts]`` entry resolves to ``app`` directly; this
    wrapper exists for ``python -m sahajiva.safety_toolkit.scenarios.tooling.cli``
    invocation symmetry.
    """
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
