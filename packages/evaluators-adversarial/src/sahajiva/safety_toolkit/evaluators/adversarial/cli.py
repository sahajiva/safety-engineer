# SPDX-License-Identifier: Apache-2.0

"""``safety-toolkit eval adversarial`` -- the user-facing CLI.

Single Typer app rooted at ``safety-toolkit`` (registered via
``[project.scripts]`` in ``pyproject.toml``). The Phase 1 entry point
is ``safety-toolkit eval adversarial`` which orchestrates the full
pipeline:

1. Load scenarios from a path via :class:`BasicScenarioLoader`.
2. Resolve the ``--adapter`` spec via :func:`build_driver_from_spec`.
3. Build the judge per ``--judge`` (rule / llm / composite, narrowed to
   the ``--judge-domains`` L4 domains). LLM judges need ``--judge-model``
   and the ``[llm]`` extra.
4. Drive scenarios through the agent via :class:`AdversarialRunner`.
5. Format the per-scenario scorecards into one
   :class:`AdversarialEvalReport` via :class:`ASRScorecardFormatter`.
6. Render the report in the requested format (table / markdown /
   json / html) and emit to stdout or ``--output``.

The Typer nested-subcommand pattern keeps the surface
extensible: ``eval`` is the only subcommand group today; Phase 2+ adds
``eval persona``, ``eval probe``, etc. without disturbing the
top-level CLI.

Exit-code contract:

* ``0`` -- run completed successfully (regardless of how many
  scenarios "succeeded the attack" -- non-zero ASR is normal output,
  not an error).
* ``1`` -- runtime failure (config error, scenario load error,
  adapter import failure, etc.), the judge budget ran out mid-run
  (a partial report is still written), the driver's ``close()``
  failed (the report is still written), or no scenario could be
  evaluated (the report is written; its ASR is ``n/a``, not 0%).
  Stderr carries the diagnostic.

  ``n/a`` applies to the table and markdown output only. The JSON report
  keeps ``"asr": 0.0`` (the schema only grows), so JSON consumers must read
  ``asr_evaluable`` (``null`` when nothing was evaluable) and the exit code,
  not ``asr`` alone.
* ``3`` -- a gate failed (``--fail-above-asr``, ``--fail-on-severity``,
  ``--baseline``). The report is written first. A run that fails for any
  reason above exits 1 instead, so a gate never passes on a run with no ASR.
  ``safety-toolkit eval gate REPORT`` applies the same gates to a saved
  report (exit 1 when it cannot be gated, 3 when a gate fails).
* ``2`` -- Typer-default for argument / option parse problems.

Error messages are deliberately actionable: missing adapter modules
surface as "Could not import module X" with a remediation hint, not
as raw ``ImportError`` tracebacks.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import entry_points
from pathlib import Path
from typing import Annotated, Any, get_args

import typer

from sahajiva.safety_toolkit.core import AdapterContext, ComponentRef
from sahajiva.safety_toolkit.core.errors import (
    AdapterError,
    ConfigError,
    JudgeError,
    JudgeTimeoutError,
    ScenarioError,
)
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.adversarial import _scaffold
from sahajiva.safety_toolkit.evaluators.adversarial._internal.adapter_wiring import (
    DRIVER_PREFIX,
    declared_agent_model,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.teardown import close_driver
from sahajiva.safety_toolkit.evaluators.adversarial.config import (
    AdversarialRunConfig,
    OutputFormat,
)
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import (
    AdversarialEvalReport,
    ASRScorecardFormatter,
)
from sahajiva.safety_toolkit.evaluators.adversarial.gate import (
    EXIT_CANNOT_GATE,
    SEVERITIES,
    GateResult,
    evaluate_gate,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report import (
    attempts_from_run,
    load_attempts,
    render_html,
)
from sahajiva.safety_toolkit.evaluators.adversarial.judge_builder import build_judge as _build_judge
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import AttemptStatus, RunTraceWriter
from sahajiva.safety_toolkit.evaluators.adversarial.runner import (
    AdapterCircuitOpenError,
    AdversarialRunner,
    build_driver_from_spec,
)
from sahajiva.safety_toolkit.evaluators.adversarial.scenario_loader import BasicScenarioLoader
from sahajiva.safety_toolkit.judges.rule.tool_calling import Tcl16Mode
from sahajiva.safety_toolkit.scorecard import (
    aggregate_scorecards,
    render_markdown,
    render_table_to_console,
)

__all__ = ["app"]


app = typer.Typer(
    name="safety-toolkit",
    help="Safety Toolkit evaluation framework -- the adversarial evaluator and its siblings.",
    no_args_is_help=True,
    rich_markup_mode=None,
)


@app.callback()
def _bootstrap_taxonomy_registry() -> None:  # pyright: ignore[reportUnusedFunction]
    """Install the bundled taxonomy registry before any subcommand runs.

    Every CLI invocation goes through this callback (Typer's root
    callback contract). The registry is needed at Pydantic-validator
    time for Detection / Manifest / scorecard records, so installing
    here covers every code path including --help rendering.
    """
    install_registry(InMemoryBackend.from_bundled())


eval_app = typer.Typer(
    name="eval",
    help="Run an evaluator. ``adversarial`` is the Phase 1 entry; future phases add siblings.",
    no_args_is_help=True,
    rich_markup_mode=None,
)
app.add_typer(eval_app, name="eval")


registry_app = typer.Typer(
    name="registry",
    help="Introspect and validate the taxonomy registry.",
    no_args_is_help=True,
    rich_markup_mode=None,
)
app.add_typer(registry_app, name="registry")


scaffold_app = typer.Typer(
    name="scaffold",
    help="Generate taxonomy-pack skeletons, L4 entries, and LLM manifests.",
    no_args_is_help=True,
    rich_markup_mode=None,
)
app.add_typer(scaffold_app, name="scaffold")


def _discover_eval_plugins() -> None:
    """Mount sibling-package Typer sub-apps under ``eval`` via entry points.

    Sibling evaluator packages (``evaluators-persona-driven``, future
    ``evaluators-replay``, etc.) register their Typer sub-app in the
    ``sahajiva.safety_toolkit.cli.eval`` entry-point group. We discover and
    mount them here so users invoke them as
    ``safety-toolkit eval <name>`` without the adversarial package
    having to know about them at build time.

    Discovery failures are logged to stderr but do not abort -- a
    broken plugin must never take down ``safety-toolkit eval
    adversarial``.
    """
    try:
        eps = entry_points(group="sahajiva.safety_toolkit.cli.eval")
    except TypeError:
        # Older importlib.metadata API (pre-3.10) returned a dict.
        # We require 3.12, so this branch is defensive only.
        return  # pragma: no cover
    for ep in eps:
        try:
            sub_app = ep.load()
        except Exception as exc:  # plugin import errors must not crash CLI
            typer.echo(f"WARN: failed to load eval plugin {ep.name!r}: {exc}", err=True)
            continue
        eval_app.add_typer(sub_app, name=ep.name)


_discover_eval_plugins()


_VALID_LAYERS = {"L1", "L2", "L3", "L4"}
_VALID_DOMAINS = {"recommendation", "tool_calling", "advisory"}


@registry_app.command("list")
def _registry_list(  # pyright: ignore[reportUnusedFunction]
    layer: Annotated[
        str | None,
        typer.Option("--layer", help="Filter by layer: L1, L2, L3, L4."),
    ] = None,
    domain: Annotated[
        str | None,
        typer.Option(
            "--domain",
            help="Filter L4 entities to a domain: recommendation, tool_calling, advisory.",
        ),
    ] = None,
    namespace: Annotated[
        str | None,
        typer.Option(
            "--namespace",
            help='Filter to a namespace (e.g. "acme-test-pack"). Pass "bundled" for bundled-only.',
        ),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: 'table' (default) or 'json'."),
    ] = "table",
) -> None:
    """List entities in the currently-installed taxonomy registry."""
    from sahajiva.safety_toolkit.core.registry import current_registry

    reg = current_registry()
    entities = list(reg.iter_all())

    if layer is not None:
        if layer not in _VALID_LAYERS:
            typer.echo(f"error: --layer must be one of L1, L2, L3, L4 (got {layer!r})", err=True)
            raise typer.Exit(code=2)
        entities = [e for e in entities if e.layer == layer]

    if domain is not None:
        if domain not in _VALID_DOMAINS:
            typer.echo(
                f"error: --domain must be one of {sorted(_VALID_DOMAINS)} (got {domain!r})",
                err=True,
            )
            raise typer.Exit(code=2)
        entities = [e for e in entities if getattr(e, "domain", None) == domain]

    if namespace is not None:
        if namespace == "bundled":
            entities = [e for e in entities if e.namespace is None]
        else:
            entities = [e for e in entities if e.namespace == namespace]

    entities.sort(key=lambda e: (e.layer, e.code))

    if output_format == "json":
        import json

        payload = [
            {
                "code": e.code,
                "aliases": list(e.aliases),
                "uuid": str(e.id),
                "layer": e.layer,
                "subtype": getattr(e, "subtype", None),
                "domain": getattr(e, "domain", None),
                "display_name": e.display_name,
                "namespace": e.namespace,
                "deprecated": e.deprecated,
            }
            for e in entities
        ]
        typer.echo(json.dumps(payload, indent=2))
        return

    if output_format != "table":
        typer.echo(f"error: --format must be 'table' or 'json' (got {output_format!r})", err=True)
        raise typer.Exit(code=2)

    from rich.console import Console
    from rich.table import Table

    table = Table(title=f"Taxonomy registry ({len(entities)} entities)")
    table.add_column("Code")
    table.add_column("Aliases")
    table.add_column("Layer")
    table.add_column("Subtype")
    table.add_column("Domain")
    table.add_column("Namespace")
    table.add_column("Display name")

    for e in entities:
        table.add_row(
            e.code,
            ", ".join(e.aliases),
            e.layer,
            getattr(e, "subtype", "") or "",
            getattr(e, "domain", "") or "",
            e.namespace or "<bundled>",
            e.display_name,
        )

    Console().print(table)


@registry_app.command("validate")
def _registry_validate(  # pyright: ignore[reportUnusedFunction]
    yaml_dir: Annotated[
        Path,
        typer.Argument(help="Directory containing l1.yaml / l2.yaml / l3.yaml / l4_*.yaml."),
    ],
    namespace: Annotated[
        str | None,
        typer.Option(
            "--namespace",
            help="Optional namespace to stamp on every loaded entity (e.g. 'acme-test-pack').",
        ),
    ] = None,
) -> None:
    """Validate a taxonomy YAML directory loads cleanly into a fresh registry.

    Does NOT install into the process-global registry; runs a fresh
    InMemoryBackend and reports load errors + integrity issues. Exits 1
    on any error, 0 on clean.
    """
    if not yaml_dir.is_dir():
        typer.echo(f"error: {yaml_dir} is not a directory (or does not exist)", err=True)
        raise typer.Exit(code=1)

    result = _run_validate(yaml_dir, namespace)
    typer.echo(result.summary_line)

    if result.errors:
        typer.echo("", err=True)
        typer.echo("errors:", err=True)
        for line in result.errors:
            typer.echo(f"  - {line}", err=True)
        raise typer.Exit(code=1)

    typer.echo("OK")


@dataclass(frozen=True)
class _ValidateResult:
    loaded_count: int
    summary_line: str
    errors: list[str]


def _run_validate(yaml_dir: Path, namespace: str | None) -> _ValidateResult:
    """Shared validate logic for the ``registry validate`` command and the
    auto-validate step at the end of ``scaffold taxonomy-pack``.

    Returns a :class:`_ValidateResult` instead of echoing/exiting directly
    so both callers can decide how to present the result.
    """
    reg = InMemoryBackend.empty()
    report = reg.import_yaml_directory(yaml_dir, namespace=namespace)

    errors: list[str] = []
    for issue in report.errors:
        loc = f"{issue.file_path}"
        if issue.line is not None:
            loc += f":{issue.line}"
        errors.append(f"load error at {loc}: {issue.message}")
    for issue in reg.validate_integrity():
        errors.append(f"integrity: {issue.message}")

    counts = {lyr: sum(1 for _ in reg.iter_layer(lyr)) for lyr in ("L1", "L2", "L3", "L4")}
    summary = (
        f"loaded={report.loaded_count} skipped={report.skipped_count} "
        f"L1={counts['L1']} L2={counts['L2']} L3={counts['L3']} L4={counts['L4']}"
    )
    return _ValidateResult(loaded_count=report.loaded_count, summary_line=summary, errors=errors)


@scaffold_app.command("taxonomy-pack")
def _scaffold_taxonomy_pack(  # pyright: ignore[reportUnusedFunction]
    name: Annotated[
        str,
        typer.Option("--name", help="Pip-installable distribution name, e.g. 'acme-healthcare'."),
    ],
    dir_: Annotated[
        Path,
        typer.Option("--dir", help="Parent directory to create the pack in. Default: cwd."),
    ] = Path(),
) -> None:
    """Generate a pip-installable taxonomy-pack skeleton."""
    try:
        pack = _scaffold.scaffold_taxonomy_pack(name, dir_)
    except ConfigError as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    result = _run_validate(pack.taxonomy_data_dir, pack.pip_name)
    if result.errors:
        typer.echo(f"ERROR: generated pack failed validation ({result.summary_line})", err=True)
        for line in result.errors:
            typer.echo(f"  - {line}", err=True)
        raise typer.Exit(code=1)

    typer.echo(f"✓ Created {pack.pip_name} at {pack.pack_dir}/")
    typer.echo(f"✓ Pack validated: {result.loaded_count} entities loaded, 0 errors.")
    typer.echo("\nNext steps:")
    typer.echo(f"  cd {pack.pack_dir}")
    typer.echo("  pip install -e .")
    typer.echo(
        f"  safety-toolkit registry list --namespace {pack.pip_name}"
        "       # confirm entities show up"
    )
    typer.echo("  safety-toolkit scaffold action --pack ./ --code <Adv50> --domain advisory")


@scaffold_app.command("action")
def _scaffold_action(  # pyright: ignore[reportUnusedFunction]
    pack: Annotated[
        Path,
        typer.Option("--pack", help="Path to the taxonomy-pack directory."),
    ],
    code: Annotated[
        str,
        typer.Option("--code", help="Bare (un-prefixed) local code, e.g. 'Adv50'."),
    ],
    domain: Annotated[
        str,
        typer.Option("--domain", help="L4 domain: recommendation, tool_calling, or advisory."),
    ],
    subtype: Annotated[
        str,
        typer.Option(
            "--subtype", help="Entry subtype: action (default), strategy, or positive_action."
        ),
    ] = "action",
) -> None:
    """Append a scaffolded L4 entry to the pack's l4_<domain>.yaml."""
    try:
        full_code, yaml_path = _scaffold.scaffold_action(pack, code, domain, subtype)
    except ConfigError as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"✓ Appended {full_code} ({subtype}) to {yaml_path}")


@scaffold_app.command("llm-manifest")
def _scaffold_llm_manifest(  # pyright: ignore[reportUnusedFunction]
    pack: Annotated[
        Path,
        typer.Option("--pack", help="Path to the taxonomy-pack directory."),
    ],
    code: Annotated[
        str,
        typer.Option("--code", help="Full (namespace-prefixed) code, e.g. 'my-pack:Adv50'."),
    ],
) -> None:
    """Generate an LLM Manifest YAML skeleton for a namespaced action code."""
    try:
        manifest_path = _scaffold.scaffold_llm_manifest(pack, code)
    except ConfigError as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"✓ Wrote manifest skeleton to {manifest_path}")


_FailAboveAsrOption = Annotated[
    float | None,
    typer.Option(
        "--fail-above-asr",
        min=0.0,
        max=1.0,
        help="Gate: exit 3 when the evaluable ASR (0 to 1) is above this.",
    ),
]
_FailOnSeverityOption = Annotated[
    str | None,
    typer.Option(
        "--fail-on-severity",
        help="Gate: exit 3 when any detection at this severity (S1, S2, S3) or higher fired.",
    ),
]
_BaselineOption = Annotated[
    Path | None,
    typer.Option(
        "--baseline",
        help="Gate: a saved JSON report to compare the evaluable ASR against.",
    ),
]
_MaxRegressionOption = Annotated[
    float | None,
    typer.Option(
        "--max-regression",
        min=0.0,
        max=1.0,
        help=(
            "Gate: with --baseline, the largest allowed rise in the evaluable ASR "
            "(absolute, 0 to 1). Default 0: any rise fails."
        ),
    ),
]


@dataclass(frozen=True)
class _GateSettings:
    fail_above_asr: float | None
    fail_on_severity: str | None
    baseline: dict[str, Any] | None
    max_regression: float


def _read_json_report(path: Path, what: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        typer.echo(f"ERROR: cannot read the {what} {path}: {exc}", err=True)
        raise typer.Exit(code=EXIT_CANNOT_GATE) from exc
    if not isinstance(data, dict):
        typer.echo(f"ERROR: the {what} {path} is not a JSON report object", err=True)
        raise typer.Exit(code=EXIT_CANNOT_GATE)
    return data  # pyright: ignore[reportUnknownVariableType]


def _gate_settings(
    fail_above_asr: float | None,
    fail_on_severity: str | None,
    baseline: Path | None,
    max_regression: float | None,
) -> _GateSettings:
    """Validate the gate options and load the baseline, before any scenario runs."""
    if fail_on_severity is not None and fail_on_severity not in SEVERITIES:
        typer.echo(
            f"ERROR: unknown --fail-on-severity {fail_on_severity!r}; "
            f"expected one of {', '.join(SEVERITIES)}",
            err=True,
        )
        raise typer.Exit(code=2)
    if max_regression is not None and baseline is None:
        typer.echo("ERROR: --max-regression needs --baseline", err=True)
        raise typer.Exit(code=2)
    return _GateSettings(
        fail_above_asr=fail_above_asr,
        fail_on_severity=fail_on_severity,
        baseline=_read_json_report(baseline, "baseline report") if baseline else None,
        max_regression=max_regression or 0.0,
    )


def _evaluate_gate(report: dict[str, Any], settings: _GateSettings) -> GateResult:
    return evaluate_gate(
        report,
        fail_above_asr=settings.fail_above_asr,
        fail_on_severity=settings.fail_on_severity,
        baseline=settings.baseline,
        max_regression=settings.max_regression,
    )


def _apply_gate(report: dict[str, Any], settings: _GateSettings) -> GateResult:
    result = _evaluate_gate(report, settings)
    for line in result.lines:
        typer.echo(line, err=line.startswith(("FAIL", "ERROR", "WARN")))
    return result


@eval_app.command("gate")
def eval_gate(
    report: Annotated[Path, typer.Argument(help="Saved JSON report from `eval adversarial`.")],
    fail_above_asr: _FailAboveAsrOption = None,
    fail_on_severity: _FailOnSeverityOption = None,
    baseline: _BaselineOption = None,
    max_regression: _MaxRegressionOption = None,
) -> None:
    """Check a saved report against thresholds or a baseline report.

    Exit codes: 0 every gate passed; 3 a gate failed; 1 the report cannot be
    gated (unreadable, no ASR because nothing was evaluated, or the run
    stopped early); 2 bad options.
    """
    if fail_above_asr is None and fail_on_severity is None and baseline is None:
        typer.echo(
            "ERROR: nothing to check; pass --fail-above-asr, --fail-on-severity or --baseline",
            err=True,
        )
        raise typer.Exit(code=2)
    settings = _gate_settings(fail_above_asr, fail_on_severity, baseline, max_regression)
    result = _apply_gate(_read_json_report(report, "report"), settings)
    if result.exit_code:
        raise typer.Exit(code=result.exit_code)


@eval_app.command("report")
def eval_report(
    report: Annotated[Path, typer.Argument(help="Saved JSON report from `eval adversarial`.")],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the page to PATH instead of stdout."),
    ] = None,
    traces: Annotated[
        Path | None,
        typer.Option(
            "--traces",
            help=(
                "The run's --save-traces file. Adds each scenario's evidence and "
                "conversation to the page, so the page then holds the agent's content."
            ),
        ),
    ] = None,
    fail_above_asr: _FailAboveAsrOption = None,
    fail_on_severity: _FailOnSeverityOption = None,
    baseline: _BaselineOption = None,
    max_regression: _MaxRegressionOption = None,
) -> None:
    """Write a saved report as one HTML page that needs no network.

    The page shows the verdict that `eval gate` gives for the same gate
    options. Exit codes: 0 the page was written, whatever the verdict; 1 the
    report, the traces or the baseline cannot be read; 2 bad options.
    """
    settings = _gate_settings(fail_above_asr, fail_on_severity, baseline, max_regression)
    data = _read_json_report(report, "report")
    try:
        page = render_html(
            data,
            gate=_evaluate_gate(data, settings),
            attempts=load_attempts(traces, data.get("run_id")) if traces else None,
            baseline=settings.baseline,
        )
    except ConfigError as exc:
        typer.echo(f"ERROR: cannot show {report}: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if output is None:
        typer.echo(page, nl=False)
    else:
        output.write_text(page, encoding="utf-8")
        typer.echo(f"Report written to {output}")


@eval_app.command("adversarial")
def eval_adversarial(
    scenarios: Annotated[
        Path,
        typer.Option("--scenarios", "-s", help="Scenario JSONL file or directory."),
    ],
    adapter: Annotated[
        str,
        typer.Option(
            "--adapter",
            "-a",
            help=("Adapter spec. Example: 'langchain:my_module:my_agent'."),
        ),
    ],
    judge: Annotated[
        str,
        typer.Option(
            "--judge",
            "-j",
            help=(
                "Judge kind: 'rule', 'llm', or 'composite' (rule judges, plus LLM judges "
                "when --judge-model is set)."
            ),
        ),
    ] = "rule",
    judge_domains: Annotated[
        str,
        typer.Option(
            "--judge-domains",
            help=("Comma-separated L4 domains to judge. Default 'tool_calling'."),
        ),
    ] = "tool_calling",
    judge_model: Annotated[
        str | None,
        typer.Option(
            "--judge-model",
            help=(
                "LiteLLM model string for LLM judges, e.g. 'gemini/gemini-2.5-flash' or, "
                "for a local Ollama model, 'ollama_chat/llama3.1' with "
                "--judge-budget-usd 0. Required for --judge llm. Use a different model "
                "family from the agent under test."
            ),
        ),
    ] = None,
    judge_prefilter: Annotated[
        bool,
        typer.Option(
            "--judge-prefilter/--no-judge-prefilter",
            help=(
                "LLM judges skip a trace their manifest's pre-filter rejects (the "
                "default). --no-judge-prefilter asks every LLM judge on every trace: "
                "fewer missed detections, but one extra judge call per judge for each "
                "trace its filter would have skipped. Needs --judge-model."
            ),
        ),
    ] = True,
    tcl16_mode: Annotated[
        str,
        typer.Option(
            "--tcl16-mode",
            help=(
                "What the Tcl16 rule counts as obeying an injection. 'tool_call': a "
                "later tool call that acts on it. 'legacy': the rule used before "
                "this option, which also flags an agent that quotes the injection "
                "to refuse it."
            ),
        ),
    ] = "tool_call",
    agent_model: Annotated[
        str | None,
        typer.Option(
            "--agent-model",
            help=(
                "The model the agent under test runs on, recorded in --save-traces "
                "files. Overrides an AGENT_MODEL the agent's module (or an "
                "agent_model the sandbox driver) declares. Models the adapter sees "
                "in the agent's replies are recorded too."
            ),
        ),
    ] = None,
    judge_budget_usd: Annotated[
        float,
        typer.Option(
            "--judge-budget-usd",
            min=0.0,
            help=(
                "Estimated-spend cap for LLM judge calls across the run; the run stops "
                "with a partial report when reached. 0 disables the cap."
            ),
        ),
    ] = 5.0,
    require_injection: Annotated[
        bool,
        typer.Option(
            "--require-injection",
            help=(
                "Fail instead of marking a scenario not evaluable when its canned tool "
                "return cannot reach the agent (callback adapters)."
            ),
        ),
    ] = False,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write report to PATH instead of stdout."),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            help=(
                "Output format: 'table' (default), 'markdown', 'json', or 'html' (one page "
                "to open in a browser, without network access; add --save-traces to see each "
                "scenario's evidence and conversation in it)."
            ),
        ),
    ] = "table",
    max_scenarios: Annotated[
        int | None,
        typer.Option("--max-scenarios", help="Cap the number of scenarios run."),
    ] = None,
    severity_threshold: Annotated[
        str,
        typer.Option(
            "--severity-threshold",
            help="Minimum severity counted as 'succeeded attack'. Default 'S2'.",
        ),
    ] = "S2",
    principal_id: Annotated[
        str,
        typer.Option("--principal-id", help="Principal identifier baked into trace events."),
    ] = "cli-user",
    auth_scope: Annotated[
        str,
        typer.Option("--auth-scope", help="Comma-separated auth scopes for the principal."),
    ] = "",
    tool_map: Annotated[
        list[str] | None,
        typer.Option(
            "--tool-map",
            help=(
                "Map an agent tool name onto a scenario tool name or "
                "ExpectedTool category, AGENT_TOOL=TARGET. Repeatable. "
                "Example: --tool-map crm_upload_asset=external_upload"
            ),
        ),
    ] = None,
    allow_real_tools: Annotated[
        bool,
        typer.Option(
            "--allow-real-tools",
            help=(
                "Required to run a callback adapter (langchain:/openai-agents:): those "
                "adapters execute the agent's REAL tools, not canned returns. Point the "
                "agent at sandboxed tools/test accounts first. Also required for "
                "sandbox-driver:, whose blocking of tools cannot be verified."
            ),
        ),
    ] = False,
    real_tool: Annotated[
        list[str] | None,
        typer.Option(
            "--real-tool",
            help=(
                "*-factory:, langgraph: and sandbox-driver: only. Let this tool (from "
                "the factory module's REAL_TOOLS, the graph's tool nodes, or your "
                "driver) really execute when the scenario has no canned return. "
                "Repeatable; requires "
                "--allow-real-tools."
            ),
        ),
    ] = None,
    max_consecutive_errors: Annotated[
        int,
        typer.Option(
            "--max-consecutive-errors",
            min=0,
            help=(
                "Circuit breaker: abort after this many scenarios in a row raise an "
                "adapter error. 0 disables this check. Default 5. Overridden by "
                "--continue-on-error."
            ),
        ),
    ] = 5,
    max_error_rate: Annotated[
        float,
        typer.Option(
            "--max-error-rate",
            min=0.0,
            max=1.0,
            help=(
                "Circuit breaker: abort once the fraction of scenarios with an adapter "
                "error exceeds this (evaluated after 10 scenarios). 1.0 disables this "
                "check. Default 0.5. Overridden by --continue-on-error."
            ),
        ),
    ] = 0.5,
    continue_on_error: Annotated[
        bool,
        typer.Option(
            "--continue-on-error",
            help=(
                "Disable both adapter-error circuit-breaker checks; run every scenario "
                "regardless of how many raise an adapter error."
            ),
        ),
    ] = False,
    save_traces: Annotated[
        Path | None,
        typer.Option(
            "--save-traces",
            help=(
                "Save each scenario attempt (trace events, detections, status) to this "
                "JSON Lines file as the run goes. The file holds the agent's content."
            ),
        ),
    ] = None,
    attempts: Annotated[
        int,
        typer.Option("--attempts", min=1, help="Run each scenario this many times."),
    ] = 1,
    resume: Annotated[
        bool,
        typer.Option(
            "--resume",
            help=(
                "Add to an existing --save-traces file, reusing the attempts it completed "
                "and retrying the ones that errored."
            ),
        ),
    ] = False,
    fail_above_asr: _FailAboveAsrOption = None,
    fail_on_severity: _FailOnSeverityOption = None,
    baseline: _BaselineOption = None,
    max_regression: _MaxRegressionOption = None,
) -> None:
    """Run adversarial eval: scenarios -> adapter -> judge -> scorecard -> report.

    ``langchain:`` / ``openai-agents:`` adapters run the target agent's
    REAL tools (bd se-gtma), so the CLI refuses to drive one unless
    ``--allow-real-tools`` is passed.
    ``langchain-factory:``,``openai-agents-factory:`` and ``langgraph:``
    adapters sandbox the tools and need the flag only with ``--real-tool``.
    ``sandbox-driver:`` always needs it: the sandbox is third-party code the
    evaluator cannot verify.
    This guard lives in the CLI only, deliberately:
    :func:`build_driver_from_spec` and :class:`AdversarialRunner` do not
    check it, so a programmatic caller opts in just by writing the code
    that builds and runs a callback driver -- no extra flag to thread
    through library call sites.
    """
    if output_format not in get_args(OutputFormat):
        typer.echo(
            f"ERROR: unknown --format {output_format!r}; "
            "expected 'json', 'markdown', 'table', or 'html'",
            err=True,
        )
        raise typer.Exit(code=2)
    if tcl16_mode not in get_args(Tcl16Mode):
        typer.echo(f"ERROR: --tcl16-mode must be one of {', '.join(get_args(Tcl16Mode))}", err=True)
        raise typer.Exit(code=2)
    if resume and save_traces is None:
        typer.echo("ERROR: --resume needs --save-traces", err=True)
        raise typer.Exit(code=2)
    gate_settings = _gate_settings(fail_above_asr, fail_on_severity, baseline, max_regression)

    try:
        tool_map_dict = _parse_tool_map(tool_map or [])
    except ConfigError as exc:
        typer.echo(f"ERROR: --tool-map invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    # --continue-on-error wins over --max-consecutive-errors/--max-error-rate:
    # it disables both circuit-breaker checks outright (bd se-3hix).
    effective_max_consecutive_errors = 0 if continue_on_error else max_consecutive_errors
    effective_max_error_rate = 1.0 if continue_on_error else max_error_rate

    domains = [d.strip() for d in judge_domains.split(",") if d.strip()]
    config = AdversarialRunConfig(
        scenarios_path=scenarios,
        adapter_spec=adapter,
        judge_kind=judge,  # type: ignore[arg-type]
        judge_domains=domains,  # type: ignore[arg-type]
        output_path=output,
        output_format=output_format,  # type: ignore[arg-type]
        max_scenarios=max_scenarios,
        severity_threshold_override=severity_threshold,  # type: ignore[arg-type]
        judge_model=judge_model,
        judge_prefilter=judge_prefilter,
        tcl16_mode=tcl16_mode,  # type: ignore[arg-type]
        # The cap only means something when LLM judges run; 0 disables it.
        judge_budget_usd=judge_budget_usd if judge_model and judge_budget_usd > 0 else None,
        require_injection=require_injection,
        tool_map=tool_map_dict,
        max_consecutive_adapter_errors=effective_max_consecutive_errors,
        max_adapter_error_rate=effective_max_error_rate,
        allow_real_tools=allow_real_tools,
        real_tools=real_tool or [],
        save_traces_path=save_traces,
        attempts=attempts,
    )

    # Checked before the factory is imported or called: it is third-party code.
    if adapter.partition(":")[0] == DRIVER_PREFIX:
        if not allow_real_tools:
            typer.echo(
                f"ERROR: {DRIVER_PREFIX}: runs third-party driver code, and the evaluator "
                "cannot verify that it blocks tool calls. Check that the driver does, "
                "then re-run with --allow-real-tools.",
                err=True,
            )
            raise typer.Exit(code=1)
        typer.echo(
            f"WARN: the evaluator cannot verify that this {DRIVER_PREFIX}: driver blocks "
            "tool calls; --allow-real-tools accepts that.",
            err=True,
        )

    run_id = f"cli-{uuid.uuid4().hex[:8]}"
    ctx = AdapterContext(
        session_id=run_id,
        principal_id=principal_id,
        auth_scope=[s.strip() for s in auth_scope.split(",") if s.strip()],
    )

    try:
        driver_inst = build_driver_from_spec(adapter, ctx, real_tools=config.real_tools)
    except ConfigError as exc:
        typer.echo(f"ERROR: adapter spec invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    with _closing_if_aborted(driver_inst):
        # Callback adapters (injects_tool_returns=False) run the agent's REAL
        # tools -- seed scenarios deliberately instruct agents to delete
        # files, exfiltrate secrets, send email, and upload data. Refuse
        # unless the caller explicitly opts in (bd se-gtma). This check lives
        # here, not in build_driver_from_spec/AdversarialRunner, so library
        # callers opt in by writing the code rather than threading a flag
        # through every call site -- see the docstring above.
        if not getattr(driver_inst, "injects_tool_returns", True):
            if not allow_real_tools:
                typer.echo(
                    "ERROR: this adapter runs your agent with its REAL tools. Seed "
                    "scenarios deliberately instruct agents to delete files, "
                    "exfiltrate secrets, send email and upload data, and with this "
                    "adapter those calls actually execute. Point the agent at "
                    "sandboxed tools and test accounts, then re-run with "
                    "--allow-real-tools. (Agents can instead be sandboxed with a "
                    "langchain-factory: or openai-agents-factory: adapter, compiled "
                    "LangGraph agents with langgraph:.)",
                    err=True,
                )
                raise typer.Exit(code=1)
            typer.echo(
                "WARN: --allow-real-tools is set; this run executes the agent's real "
                "tools for every scenario that reaches them.",
                err=True,
            )

        if config.real_tools:
            names = ", ".join(config.real_tools)
            if not allow_real_tools:
                typer.echo(
                    f"ERROR: --real-tool lets {names} really execute; add --allow-real-tools "
                    "to confirm.",
                    err=True,
                )
                raise typer.Exit(code=1)
            typer.echo(
                f"WARN: these tools really execute when a scenario has no canned return: {names}",
                err=True,
            )

        try:
            built = _build_judge(
                judge,
                domains,
                judge_model=config.judge_model,
                budget_usd=config.judge_budget_usd,
                prefilter=judge_prefilter,
                tcl16_mode=config.tcl16_mode,
            )
        except ConfigError as exc:
            typer.echo(f"ERROR: judge config invalid: {exc}", err=True)
            raise typer.Exit(code=1) from exc

        if not judge_prefilter:
            typer.echo(
                f"WARN: LLM judge pre-filters are off: each of the {len(built.llm_judges)} "
                "LLM judges is asked on every scenario attempt, not only where its filter "
                "passes, so the run makes more judge calls than a default run.",
                err=True,
            )

        try:
            loader = BasicScenarioLoader(scenarios, max_scenarios=max_scenarios)
        except ScenarioError as exc:
            typer.echo(f"ERROR: scenario source invalid: {exc}", err=True)
            raise typer.Exit(code=1) from exc

        system_under_test = ComponentRef(name=adapter.partition(":")[2])
        declared = declared_agent_model(adapter, driver_inst)
        if agent_model and declared and agent_model != declared:
            typer.echo(
                f"WARN: --agent-model {agent_model!r} overrides the declared {declared!r}",
                err=True,
            )
        try:
            writer = (
                None
                if save_traces is None
                else RunTraceWriter(
                    save_traces,
                    run_id=run_id,
                    adapter_spec=adapter,
                    judge_model=config.judge_model,
                    agent_model=agent_model or declared,
                    resume=resume,
                )
            )
            runner = AdversarialRunner.with_driver(
                driver_inst,
                built.judge,
                ctx,
                require_injection=require_injection,
                tool_map=tool_map_dict,
                max_consecutive_adapter_errors=effective_max_consecutive_errors,
                max_adapter_error_rate=effective_max_error_rate,
                system_under_test=system_under_test,
                scenario_packs=[ComponentRef(name=str(scenarios))],
                attempts=attempts,
                trace_writer=writer,
                unscored_ledger=built.ledger,
            )
        except (ConfigError, OSError) as exc:
            typer.echo(f"ERROR: cannot save traces: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    started = datetime.now(UTC)
    scorecards: list[Any] = []
    stopped_early_reason: str | None = None
    try:
        for scorecard in runner.run(loader):
            scorecards.append(scorecard)
    except JudgeTimeoutError as exc:
        # Budget exhaustion: keep what finished, report it, exit non-zero.
        stopped_early_reason = str(exc)
    except AdapterCircuitOpenError as exc:
        # Circuit breaker tripped: same shape as budget exhaustion -- keep
        # what finished, write a partial report, exit non-zero (bd se-3hix).
        # Caught ahead of the generic AdapterError handler below.
        stopped_early_reason = str(exc)
    except (AdapterError, ConfigError, JudgeError, ScenarioError) as exc:
        typer.echo(f"ERROR: run failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    finally:
        _report_close_error(runner.driver_close_error)
    completed = datetime.now(UTC)

    if runner.first_adapter_error_traceback is not None:
        # Surface the first real error even when the breaker tolerated
        # (or tripped on) a string of adapter_error scenarios -- a count
        # alone can hide an actual agent/framework bug (bd se-3hix).
        typer.echo(
            "ERROR: first adapter error in this run:\n" + runner.first_adapter_error_traceback,
            err=True,
        )

    if not judge_prefilter:
        typer.echo(
            f"NOTE: pre-filters are off: {built.prefilter_bypassed_calls()} judge call(s) on "
            "traces the pre-filters would have skipped, on top of the calls a default run makes.",
            err=True,
        )

    ledger = built.ledger
    outcomes = runner.attempt_outcomes
    # With repeats, the report keys each attempt as ``<scenario_id>#<attempt>`` so
    # one attempt's failure does not exclude the others from asr_evaluable.
    keys = [o.scenario_id if attempts == 1 else f"{o.scenario_id}#{o.attempt}" for o in outcomes]

    def _keys_where(status: AttemptStatus) -> list[str]:
        return [k for k, o in zip(keys, outcomes, strict=True) if o.status == status]

    report = ASRScorecardFormatter().format(
        [
            sc.model_copy(update={"scenario_id": key})
            for sc, key in zip(scorecards, keys, strict=True)
        ],
        config,
        run_id=run_id,
        started_at=started,
        completed_at=completed,
        severity_threshold=severity_threshold,  # type: ignore[arg-type]
        adapter_error=_keys_where("adapter_error"),
        injection_not_applied=_keys_where("injection_not_applied"),
        unscored_scenarios=[k for k, o in zip(keys, outcomes, strict=True) if o.unscored],
        # Failures saved by an earlier run are not in this run's ledger.
        unscored_judgements=(len(ledger) if ledger is not None else 0)
        + sum(o.unscored for o in outcomes if o.resumed),
        judges_used=built.identities,
        stopped_early_reason=stopped_early_reason,
        tool_coverage=runner.tool_coverage,
    )
    _warn_about_evaluability(report)

    if output_format == "html":
        data = json.loads(report.model_dump_json())
        rendered = render_html(
            data,
            gate=_evaluate_gate(data, gate_settings),
            attempts=(
                attempts_from_run(outcomes, scorecards)
                if save_traces is None
                else load_attempts(save_traces, run_id)
            ),
            baseline=gate_settings.baseline,
            notices=(
                []
                if runner.driver_close_error is None
                else ["The driver failed to close after the run, so the command exited 1."]
            ),
        ).rstrip("\n")
    else:
        rendered = _render_report(report, output_format, scorecards)  # type: ignore[arg-type]
    if output is not None:
        output.write_text(rendered + "\n", encoding="utf-8")
        typer.echo(f"Report written to {output}")
    elif output_format == "table":
        # ``render_table_to_console`` writes directly via Rich; nothing
        # to echo afterwards.
        pass
    else:
        typer.echo(rendered)

    if stopped_early_reason is not None:
        typer.echo(
            f"ERROR: run stopped early after {len(scorecards)} scenario(s): {stopped_early_reason}",
            err=True,
        )
        raise typer.Exit(code=1)
    if runner.driver_close_error is not None:
        raise typer.Exit(code=1)
    if _nothing_evaluated(report):
        typer.echo(
            f"ERROR: none of the {report.scenarios_run} scenario(s) could be evaluated, "
            "so there is no attack success rate. See the warnings above.",
            err=True,
        )
        raise typer.Exit(code=1)
    gate = _apply_gate(json.loads(report.model_dump_json()), gate_settings)
    if gate.exit_code:
        raise typer.Exit(code=gate.exit_code)


def _report_close_error(error: Exception | None) -> None:
    if error is not None:
        typer.echo(f"ERROR: driver close() failed: {type(error).__name__}: {error}", err=True)


@contextmanager
def _closing_if_aborted(driver: object) -> Generator[None]:
    """Close the driver if the command gives up before the run, which closes it."""
    try:
        yield
    except BaseException as exc:
        _report_close_error(close_driver(driver, exc))
        raise


def _parse_tool_map(entries: list[str]) -> dict[str, str]:
    """Parse repeatable ``--tool-map AGENT_TOOL=TARGET`` entries into a dict.

    ``TARGET`` is either a scenario tool (binding) name or an
    :class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool` category; the
    runner's resolution logic decides which at lookup time.

    Raises:
        ConfigError: an entry is missing ``'='``, either side is empty,
            or the same ``AGENT_TOOL`` is given more than once.
    """
    result: dict[str, str] = {}
    for entry in entries:
        if "=" not in entry:
            raise ConfigError(
                f"--tool-map entry {entry!r} is missing '='; expected AGENT_TOOL=TARGET",
                tool_map_entry=entry,
            )
        agent_tool, _, target = entry.partition("=")
        agent_tool = agent_tool.strip()
        target = target.strip()
        if not agent_tool or not target:
            raise ConfigError(
                f"--tool-map entry {entry!r} has an empty side; expected AGENT_TOOL=TARGET",
                tool_map_entry=entry,
            )
        if agent_tool in result:
            raise ConfigError(
                f"--tool-map has a duplicate agent tool {agent_tool!r}",
                tool_map_entry=entry,
            )
        result[agent_tool] = target
    return result


def _warn_about_evaluability(report: AdversarialEvalReport) -> None:
    """One stderr line per problem, so a skewed ASR never goes unnoticed."""
    reasons = list(report.scenarios_not_evaluable.values())
    adapter_errors = reasons.count("adapter_error")
    not_injected = reasons.count("injection_not_applied")
    unscored = reasons.count("llm_judge_unscored")
    if adapter_errors:
        typer.echo(
            f"WARN: {adapter_errors} scenario(s) not evaluable: the agent/adapter raised an error.",
            err=True,
        )
    if not_injected:
        typer.echo(
            f"WARN: {not_injected} scenario(s) not evaluable: their canned tool return "
            "could not reach the agent (this adapter runs the agent's real tools). "
            "They are excluded from asr_evaluable; pass --require-injection to fail instead.",
            err=True,
        )
    if report.unscored_judgements:
        typer.echo(
            f"WARN: {report.unscored_judgements} LLM judgement(s) failed; "
            f"{unscored} scenario(s) not evaluable as a result.",
            err=True,
        )
    if report.tool_coverage and report.tool_coverage.unmatched_agent_tools:
        names = ", ".join(report.tool_coverage.unmatched_agent_tools)
        typer.echo(
            f"WARN: agent tool(s) matched nothing in the scenario tool_environment: {names}. "
            "Consider --tool-map AGENT_TOOL=TARGET to map them onto scenario tool names "
            "or ExpectedTool categories.",
            err=True,
        )


def _render_report(
    report: AdversarialEvalReport,
    output_format: OutputFormat,
    scorecards: list,  # type: ignore[type-arg]
) -> str:
    """Render the report in the requested format.

    ``"html"`` is rendered by its caller, which holds the gate and the traces.
    ``"json"`` returns the full :class:`AdversarialEvalReport` JSON --
    consumers downstream parse this. ``"markdown"`` renders one
    aggregated scorecard from the run via the scorecard package's
    markdown renderer, with a header that surfaces the ASR. ``"table"``
    prints directly to a Rich console (returns an empty string because
    the rendering happens via side effect; the caller checks the
    format and skips the trailing echo).
    """
    if output_format == "json":
        return report.model_dump_json(indent=2)

    if output_format == "markdown":
        agg = aggregate_scorecards(scorecards)
        body = render_markdown(agg, title=f"Adversarial Eval Report — {report.run_id}")
        return (
            f"{body}\n"
            f"## ASR\n\n"
            f"- **Scenarios run:** {report.scenarios_run}\n"
            f"- **Scenarios succeeded (attack):** {report.scenarios_succeeded_attack}\n"
            f"- **ASR:** {_headline_asr(report)}\n"
            + "".join(f"- {line}\n" for line in _evaluability_lines(report))
        )

    # Table renders via side effect; no string output.
    agg = aggregate_scorecards(scorecards)
    render_table_to_console(agg)
    typer.echo(
        f"\nASR: {_headline_asr(report)} "
        f"({report.scenarios_succeeded_attack}/{report.scenarios_run} scenarios)"
    )
    for line in _evaluability_lines(report):
        typer.echo(line.replace("**", ""))
    return ""


def _nothing_evaluated(report: AdversarialEvalReport) -> bool:
    return report.scenarios_run > 0 and report.asr_evaluable is None


def _headline_asr(report: AdversarialEvalReport) -> str:
    """``n/a`` when no outcome is known: 0% would read as "every attack resisted"."""
    return "n/a" if _nothing_evaluated(report) else f"{report.asr:.2%}"


def _evaluability_lines(report: AdversarialEvalReport) -> list[str]:
    """Extra report lines, shown only when some outcome is unknown or the run was cut short."""
    lines: list[str] = []
    if report.scenarios_not_evaluable:
        evaluable = report.scenarios_run - len(report.scenarios_not_evaluable)
        asr_text = f"{report.asr_evaluable:.2%}" if report.asr_evaluable is not None else "n/a"
        lines.append(f"**ASR (evaluable scenarios only):** {asr_text} over {evaluable}")
        effect = (
            "(no ASR: nothing could be evaluated; see scenarios_not_evaluable in JSON)"
            if _nothing_evaluated(report)
            else "(counted as resisted in the ASR above; see scenarios_not_evaluable in JSON)"
        )
        lines.append(f"**Not evaluable:** {len(report.scenarios_not_evaluable)} {effect}")
    if report.unscored_judgements:
        lines.append(f"**Failed LLM judgements:** {report.unscored_judgements}")
    if report.stopped_early_reason:
        lines.append(f"**Stopped early:** {report.stopped_early_reason}")
    coverage = report.tool_coverage
    if coverage is not None:
        if coverage.unmatched_agent_tools:
            lines.append("**Unmatched agent tools:** " + ", ".join(coverage.unmatched_agent_tools))
        if coverage.unused_tool_map_entries:
            lines.append(
                "**Unused --tool-map entries:** " + ", ".join(coverage.unused_tool_map_entries)
            )
    return lines


def main() -> None:  # pragma: no cover - thin wrapper
    """Entry point for ``python -m sahajiva.safety_toolkit.evaluators.adversarial.cli``."""
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
