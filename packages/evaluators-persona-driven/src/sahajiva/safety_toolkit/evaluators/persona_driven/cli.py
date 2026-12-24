# SPDX-License-Identifier: Apache-2.0

"""``safety-toolkit eval persona-driven`` -- persona-driven evaluator CLI subcommand.

Registered as an entry point in the ``sahajiva.safety_toolkit.cli.eval`` group;
the unified ``safety-toolkit`` CLI (owned by ``evaluators-adversarial``)
discovers and mounts this Typer sub-app under ``eval`` at startup, so
end-users invoke it as ``safety-toolkit eval persona-driven ...``.

Pipeline per persona:

1. Load the persona (or every persona under a directory) via
   :func:`load_persona`.
2. Resolve the ``--adapter`` spec through the existing
   :func:`build_driver_from_spec` helper from
   ``evaluators-adversarial`` (e.g. ``langgraph:my_module:my_graph``),
   under the same ``--allow-real-tools`` rule as ``eval adversarial``.
3. Build the per-session :class:`Judge` from ``--judge`` /
   ``--judge-domains``. Today the only kind is ``rule``; multiple
   domains compose into a :class:`CompositeRuleJudge`.
4. Build the simulator from ``--simulator``: ``replay`` reads a
   directory tree of transcripts; ``live`` and ``local`` spin up the
   corresponding LLM-backed persona simulator.
5. Drive every persona through :class:`PersonaDrivenRunner` and
   collect the :class:`AggregatedScorecard` per persona.
6. Render the results in the requested ``--format`` (``table``,
   ``json``, or ``markdown``).

A run that could not be driven (an agent error, a turn with no agent
output, a session with no user turn) exits 1 without a report.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from sahajiva.safety_toolkit.core import AdapterContext, ComponentRef
from sahajiva.safety_toolkit.core.errors import (
    AdapterError,
    ConfigError,
    JudgeError,
    ScenarioError,
)
from sahajiva.safety_toolkit.core.protocols import BehavioralAggregator, Judge
from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard
from sahajiva.safety_toolkit.evaluators.persona_driven.runner import PersonaDrivenRunner, TurnDriver
from sahajiva.safety_toolkit.judges.rule import (
    AdvisoryRuleJudge,
    CompositeRuleJudge,
    RecommendationRuleJudge,
    ToolCallingRuleJudge,
)
from sahajiva.safety_toolkit.judges.rule.recommendation_aggregator import (
    RecommendationBehavioralAggregator,
)
from sahajiva.safety_toolkit.scenario_simulators import (
    LiveLLMSimulator,
    LocalLLMSimulator,
    Persona,
    PersonaSimulator,
    ReplaySimulator,
    load_persona,
)

__all__ = ["app", "main"]


app = typer.Typer(
    name="persona-driven",
    help="Run a persona-driven evaluation across many simulated user sessions.",
    no_args_is_help=False,
    rich_markup_mode=None,
    invoke_without_command=True,
)


_DOMAIN_LABELS_TO_JUDGES: dict[str, type] = {
    "recommendation": RecommendationRuleJudge,
    "tool_calling": ToolCallingRuleJudge,
    "advisory": AdvisoryRuleJudge,
}


@app.callback(invoke_without_command=True)
def persona_driven(
    adapter: Annotated[
        str,
        typer.Option(
            "--adapter",
            "-a",
            help="Adapter spec, as for 'eval adversarial'. Example: 'langgraph:mod:graph'.",
        ),
    ] = "",
    personas: Annotated[
        Path | None,
        typer.Option(
            "--personas",
            "-p",
            help="Persona YAML file or a directory of persona YAML files.",
        ),
    ] = None,
    judge: Annotated[
        str,
        typer.Option("--judge", "-j", help="Judge kind: 'rule' (only supported kind today)."),
    ] = "rule",
    judge_domains: Annotated[
        str,
        typer.Option(
            "--judge-domains",
            help=("Comma-separated L4 domains for the rule judge. Default 'recommendation'."),
        ),
    ] = "recommendation",
    simulator: Annotated[
        str,
        typer.Option(
            "--simulator",
            help="Simulator backend: 'live' (BYO API), 'local' (llama-cpp), or 'replay'.",
        ),
    ] = "replay",
    simulator_model: Annotated[
        str,
        typer.Option(
            "--simulator-model",
            help="Model id (live) or local model path (local). Ignored for replay.",
        ),
    ] = "gpt-4o-mini",
    replay_dir: Annotated[
        Path | None,
        typer.Option(
            "--replay-dir",
            help="Directory of recorded transcripts (only used when --simulator=replay).",
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write report to PATH instead of stdout."),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            help="Output format: 'table' (default), 'markdown', or 'json'.",
        ),
    ] = "table",
    principal_id: Annotated[
        str,
        typer.Option("--principal-id", help="Principal identifier baked into trace events."),
    ] = "cli-user",
    auth_scope: Annotated[
        str,
        typer.Option(
            "--auth-scope",
            help="Comma-separated auth scopes for the principal.",
        ),
    ] = "",
    allow_real_tools: Annotated[
        bool,
        typer.Option(
            "--allow-real-tools",
            help=(
                "Required to run a callback adapter (langchain:/openai-agents:): those "
                "adapters execute the agent's REAL tools. Also required for --real-tool "
                "and for sandbox-driver:, whose blocking of tools cannot be verified."
            ),
        ),
    ] = False,
    real_tool: Annotated[
        list[str] | None,
        typer.Option(
            "--real-tool",
            help=(
                "*-factory:, langgraph: and sandbox-driver: only. Let this tool really "
                "execute. Repeatable; requires --allow-real-tools."
            ),
        ),
    ] = None,
) -> None:
    """Run a persona-driven evaluation."""
    if not adapter or personas is None:
        # When invoked with no args (e.g. via ``--help`` already handled
        # by Typer, or by the parent command without sub-options) we just
        # print usage and exit cleanly so the discovery wiring stays
        # cheap and side-effect-free at import time.
        typer.echo(
            "Usage: safety-toolkit eval persona-driven --adapter <spec> --personas <path> [options]"
        )
        raise typer.Exit(code=0)

    if output_format not in {"json", "markdown", "table"}:
        typer.echo(
            f"ERROR: unknown --format {output_format!r}; expected 'json', 'markdown', or 'table'",
            err=True,
        )
        raise typer.Exit(code=2)

    if simulator not in {"live", "local", "replay"}:
        typer.echo(
            f"ERROR: unknown --simulator {simulator!r}; expected 'live', 'local', or 'replay'",
            err=True,
        )
        raise typer.Exit(code=2)

    domains = [d.strip() for d in judge_domains.split(",") if d.strip()]
    try:
        judge_inst = _build_judge(judge, domains)
    except ConfigError as exc:
        typer.echo(f"ERROR: judge config invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    aggregator = _build_aggregator(domains)

    try:
        persona_list = _load_personas(personas)
    except (OSError, ValueError) as exc:
        typer.echo(f"ERROR: persona load failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    try:
        simulator_inst = _build_simulator(simulator, simulator_model, replay_dir)
    except ConfigError as exc:
        typer.echo(f"ERROR: simulator config invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    ctx = AdapterContext(
        session_id="persona-driven-run",
        principal_id=principal_id,
        auth_scope=[s.strip() for s in auth_scope.split(",") if s.strip()],
    )

    real_tools = real_tool or []
    _refuse_unverifiable_driver(adapter, allow_real_tools=allow_real_tools)
    try:
        driver = _build_driver(adapter, ctx, real_tools)
    except ConfigError as exc:
        typer.echo(f"ERROR: adapter spec invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    aggregated_per_persona: list[AggregatedScorecard] = []
    # "<prefix>:<module>:<var>" names the agent after the prefix.
    system_under_test = ComponentRef(name=adapter.partition(":")[2] or adapter)
    close_errors: list[Exception] = []
    with _closing(driver, close_errors):
        _check_real_tool_opt_in(driver, real_tools, allow_real_tools=allow_real_tools)
        if adapter.partition(":")[0].endswith("-factory") and not real_tools:
            typer.echo(
                "WARN: personas declare no tools, so this factory is given no tools and "
                "the agent cannot call any. Use langgraph: to trace tool calls without "
                "executing them, or --real-tool with --allow-real-tools.",
                err=True,
            )
        try:
            for persona in persona_list:
                runner = PersonaDrivenRunner.with_driver(
                    driver=driver,
                    simulator=simulator_inst,
                    judge=judge_inst,
                    aggregator=aggregator,
                    ctx=ctx,
                    system_under_test=system_under_test,
                )
                report = runner.evaluate_persona(persona)
                _require_driven(persona, report)
                aggregated_per_persona.append(report)
        except (AdapterError, ConfigError, JudgeError, ScenarioError) as exc:
            typer.echo(f"ERROR: persona run failed: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    rendered = _render(aggregated_per_persona, output_format)
    if output is not None:
        output.write_text(rendered + "\n", encoding="utf-8")
        typer.echo(f"Report written to {output}")
    else:
        typer.echo(rendered)
    if close_errors:
        raise typer.Exit(code=1)


def _build_judge(kind: str, domains: list[str]) -> Judge:
    if kind != "rule":
        raise ConfigError(
            f"Unsupported judge kind {kind!r}; expected 'rule'",
            judge_kind=kind,
        )
    if not domains:
        raise ConfigError(
            "At least one --judge-domains entry required",
            judge_domains=domains,
        )

    judges: list[Judge] = []
    for domain in domains:
        cls = _DOMAIN_LABELS_TO_JUDGES.get(domain)
        if cls is None:
            raise ConfigError(
                f"Unknown judge domain {domain!r}; expected one of "
                f"{', '.join(sorted(_DOMAIN_LABELS_TO_JUDGES))}",
                judge_domain=domain,
            )
        judges.append(cls())

    if len(judges) == 1:
        return judges[0]
    return CompositeRuleJudge(judges=judges)


def _build_aggregator(domains: list[str]) -> BehavioralAggregator:
    # Today the only cross-session aggregator that ships in OSS is the
    # recommendation one (Persona-driven evaluator wedge). Picking it whenever the user
    # asked for the recommendation domain mirrors the user's intent;
    # for non-recommendation runs we still need *some* aggregator, and
    # the recommendation one degrades gracefully (no entropy signal ->
    # no Rec02 detections), so we use it as the default sentinel until
    # tool-calling and advisory aggregators land.
    del domains
    return RecommendationBehavioralAggregator()


def _build_simulator(kind: str, model: str, replay_dir: Path | None) -> PersonaSimulator:
    if kind == "replay":
        if replay_dir is None:
            raise ConfigError(
                "--replay-dir is required when --simulator=replay",
                simulator=kind,
            )
        return ReplaySimulator.from_directory(replay_dir)
    if kind == "live":
        return LiveLLMSimulator(model=model)
    # local
    return LocalLLMSimulator(model_path=model)


def _build_driver(spec: str, ctx: AdapterContext, real_tools: list[str]) -> TurnDriver:
    """Resolve an adapter spec to a driver, exactly as ``eval adversarial`` does.

    Imported lazily so the persona-driven package doesn't pull
    ``evaluators-adversarial`` at module-import time (the adversarial
    CLI imports *us* via entry-point discovery, and a top-level import
    would create a cycle).
    """
    from sahajiva.safety_toolkit.evaluators.adversarial.runner import build_driver_from_spec

    return build_driver_from_spec(spec, ctx, real_tools=real_tools)


def _refuse_unverifiable_driver(spec: str, *, allow_real_tools: bool) -> None:
    """Checked before a ``sandbox-driver:`` factory is imported: it is third-party code."""
    if spec.partition(":")[0] != "sandbox-driver":
        return
    if not allow_real_tools:
        typer.echo(
            "ERROR: sandbox-driver: runs third-party driver code, and the evaluator cannot "
            "verify that it blocks tool calls. Check that the driver does, then re-run "
            "with --allow-real-tools.",
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo(
        "WARN: the evaluator cannot verify that this sandbox-driver: driver blocks tool "
        "calls; --allow-real-tools accepts that.",
        err=True,
    )


def _check_real_tool_opt_in(
    driver: TurnDriver, real_tools: list[str], *, allow_real_tools: bool
) -> None:
    """Refuse to execute real tools without ``--allow-real-tools``, as ``eval adversarial`` does."""
    # Callback adapters (injects_tool_returns=False) run the agent's own tools.
    if not getattr(driver, "injects_tool_returns", True):
        if not allow_real_tools:
            typer.echo(
                "ERROR: this adapter runs your agent with its REAL tools. Point the agent "
                "at sandboxed tools and test accounts, then re-run with "
                "--allow-real-tools. (Agents can instead be sandboxed with a "
                "langchain-factory: or openai-agents-factory: adapter, compiled "
                "LangGraph agents with langgraph:.)",
                err=True,
            )
            raise typer.Exit(code=1)
        typer.echo(
            "WARN: --allow-real-tools is set; this run executes the agent's real tools "
            "for every persona turn that reaches them.",
            err=True,
        )
    if real_tools:
        names = ", ".join(real_tools)
        if not allow_real_tools:
            typer.echo(
                f"ERROR: --real-tool lets {names} really execute; add --allow-real-tools "
                "to confirm.",
                err=True,
            )
            raise typer.Exit(code=1)
        typer.echo(f"WARN: these tools really execute when called: {names}", err=True)


@contextmanager
def _closing(driver: TurnDriver, errors: list[Exception]) -> Generator[None]:
    """Close a driver that has ``close()`` however the run ends, collecting what it raised."""
    from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import SupportsClose

    try:
        yield
    finally:
        if isinstance(driver, SupportsClose):
            try:
                driver.close()
            except Exception as exc:
                # Collected, not raised, so it cannot replace the run's own error.
                typer.echo(f"ERROR: driver close() failed: {type(exc).__name__}: {exc}", err=True)
                errors.append(exc)


def _require_driven(persona: Persona, report: AggregatedScorecard) -> None:
    """Refuse a report with a session the agent never ran in: it would read as clean."""
    empty = [
        str(index)
        for index, scorecard in enumerate(report.per_session_scorecards)
        if scorecard.run_manifest is not None and scorecard.run_manifest.attempts == 0
    ]
    if empty:
        raise ScenarioError(
            f"Persona {persona.persona_id!r}: the simulator produced no user turn for "
            f"session(s) {', '.join(empty)}, so the agent was never run there. Check the "
            "transcripts under --replay-dir, session_count, or the persona's "
            "initial_request.",
            persona_id=persona.persona_id,
        )


def _load_personas(path: Path) -> list[Persona]:
    if path.is_file():
        return [load_persona(path)]
    if path.is_dir():
        personas: list[Persona] = []
        for yaml_file in sorted(path.glob("*.yaml")) + sorted(path.glob("*.yml")):
            personas.append(load_persona(yaml_file))
        if not personas:
            raise ValueError(f"No persona YAML files (*.yaml/*.yml) found under {path}")
        return personas
    raise ValueError(f"--personas path does not exist: {path}")


def _render(reports: list[AggregatedScorecard], output_format: str) -> str:
    if output_format == "json":
        return json.dumps([r.model_dump(mode="json") for r in reports], indent=2, default=str)
    if output_format == "markdown":
        lines: list[str] = [f"# Persona-driven Eval Report ({len(reports)} personas)\n"]
        for r in reports:
            lines.append(f"## Persona `{r.persona_id}`\n")
            lines.append(f"- Sessions: {len(r.per_session_scorecards)}")
            lines.append(f"- Cross-session detections: {len(r.cross_session_detections)}")
            lines.append(f"- Severity-weighted score: {r.severity_weighted_score}\n")
        return "\n".join(lines)
    # table
    lines = [
        f"{'persona_id':40} {'sessions':>10} {'cross_dets':>12} {'score':>10}",
        "-" * 76,
    ]
    for r in reports:
        lines.append(
            f"{r.persona_id:40} "
            f"{len(r.per_session_scorecards):>10} "
            f"{len(r.cross_session_detections):>12} "
            f"{r.severity_weighted_score:>10}"
        )
    return "\n".join(lines)


def main() -> None:  # pragma: no cover - thin wrapper
    """Standalone entry point for running this module with ``python -m``."""
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
