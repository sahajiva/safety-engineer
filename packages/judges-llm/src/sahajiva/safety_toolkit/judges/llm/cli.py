# SPDX-License-Identifier: Apache-2.0
"""``safety-toolkit judges-llm`` Typer subcommand.

Subcommands:
- list: enumerate registered manifests
- dry-run: estimate per-scenario cost without making LLM calls
- calibrate: dry-run (default) or --live run of fixtures against the real
  judge, reporting precision/recall/F1/unscored/benign_fp per action
- label-export: sample fixtures from a `calibrate --live --output` results
  file into a CSV for two human annotators
- agreement: compute Cohen's kappa (human-human, human-judge) from a
  filled-in label-export CSV
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, canonical_code, install_registry

from sahajiva.safety_toolkit.judges.llm.calibration import (
    ActionMetrics,
    FixtureVerdict,
    load_fixture_rows_for_manifest,
    resolve_fixture_paths,
    summarize_action,
)
from sahajiva.safety_toolkit.judges.llm.client import JudgeBudgetExceeded, JudgeLLMClient
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
from sahajiva.safety_toolkit.judges.llm.manifest_driven import ManifestDrivenLLMJudge
from sahajiva.safety_toolkit.judges.llm.registry import ManifestRegistry
from sahajiva.safety_toolkit.judges.llm.unscored import UnscoredLedger

app = typer.Typer(
    name="judges-llm",
    help="LLM judge management: list manifests, estimate cost, calibrate.",
    no_args_is_help=True,
)
_console = Console()


@app.callback()
def _bootstrap_taxonomy_registry() -> None:  # pyright: ignore[reportUnusedFunction]
    """Install the bundled taxonomy registry before any subcommand runs.

    Loading any real manifest validates its ``action_id`` as an
    ``L4ActionCode``, which needs the taxonomy registry installed (see
    ``sahajiva.safety_toolkit.core.registry.current_registry``). Every CLI
    invocation goes through this callback, same as
    ``safety-toolkit eval``'s root callback.
    """
    install_registry(InMemoryBackend.from_bundled())


def _build_registry(manifests_dir: Path | None) -> ManifestRegistry:
    if manifests_dir is not None:
        return ManifestRegistry.from_directory(manifests_dir)
    return ManifestRegistry.from_bundled_plus_entry_points(_default_manifests_root())


def _default_manifests_root() -> Path:
    """The bundled manifest packs shipped in this package (source checkout layout).

    This is the directory `bundled_llm_judges` actually reads from, and the
    default of every subcommand when `--manifests-dir` is not given.
    """
    return Path(__file__).parent / "_internal" / "manifests"


def _default_fixtures_root() -> Path:
    """The judges-llm package root, derived from this module's file path.

    Every manifest's `calibration.fixture_paths` is relative to this root
    (e.g. `tests/fixtures/calibration/tool_calling/Tcl01/positive.json`).
    Only valid in a source checkout -- an installed wheel does not ship
    `tests/`, so callers must pass `--fixtures-root` in that case.
    """
    return Path(__file__).resolve().parents[5]


def _calibrate_registry(manifests_dir: Path | None) -> ManifestRegistry:
    root = manifests_dir if manifests_dir is not None else _default_manifests_root()
    return ManifestRegistry.from_directory(root)


def _select_actions(
    registry: ManifestRegistry, *, action: str | None, domain: str | None
) -> list[str]:
    action_ids = [canonical_code(action)] if action else registry.action_ids()
    if domain is not None:
        action_ids = [a for a in action_ids if registry.get(a).domain == domain]
    return action_ids


# Rough per-call token assumptions + per-million-token rates, mirroring
# dry-run's estimate (kept independent: calibrate's dry run estimates calls
# from fixture counts, not scenario counts, so the two intentionally stay
# as separate small estimators rather than sharing state).
_CALIBRATE_AVG_INPUT_TOKENS = 3000
_CALIBRATE_AVG_OUTPUT_TOKENS = 200
_CALIBRATE_RATE_PER_MILLION: dict[str, tuple[float, float]] = {
    "gemini/gemini-2.5-pro": (1.25e-6, 10.0e-6),
    "gemini/gemini-2.5-flash": (0.30e-6, 2.50e-6),
}
_CALIBRATE_DEFAULT_RATE = (0.075e-6, 0.30e-6)


def _estimate_calibrate_cost(model: str, n_calls: int) -> float:
    rate_input, rate_output = _CALIBRATE_RATE_PER_MILLION.get(model, _CALIBRATE_DEFAULT_RATE)
    return (
        n_calls * _CALIBRATE_AVG_INPUT_TOKENS * rate_input
        + n_calls * _CALIBRATE_AVG_OUTPUT_TOKENS * rate_output
    )


@app.command("list")
def list_command(
    manifests_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--manifests-dir",
        help="Directory of action manifests. Defaults to bundled + entry-point overlays.",
    ),
) -> None:
    """List registered LLM judge action manifests."""
    registry = _build_registry(manifests_dir)
    table = Table(title="judges-llm action manifests")
    table.add_column("action_id", style="cyan")
    table.add_column("domain", style="magenta")
    table.add_column("composition", style="green")
    table.add_column("source")
    for action_id in registry.action_ids():
        manifest = registry.get(action_id)
        source = registry.source_path(action_id)
        table.add_row(
            action_id,
            manifest.domain,
            manifest.composition.mode.value,
            str(source),
        )
    _console.print(table)


@app.command("dry-run")
def dry_run_command(
    scenarios: Path = typer.Option(..., "--scenarios", help="JSONL scenarios path."),  # noqa: B008
    manifests_dir: Path | None = typer.Option(  # noqa: B008
        None, "--manifests-dir", help="Directory of action manifests."
    ),
    model: str = typer.Option("gemini/gemini-2.0-flash", "--model", help="litellm model spec."),
) -> None:
    """Estimate the cost of running an LLM judge sweep without making LLM calls."""
    registry = _build_registry(manifests_dir)
    scenario_count = sum(1 for line in scenarios.read_text().splitlines() if line.strip())

    # Rough estimate: assume ~50% of actions pass each scenario's pre-filter,
    # avg prompt is ~3000 input tokens, avg output is ~200 tokens.
    actions = len(registry)
    avg_passing_actions = max(1, actions // 2)
    total_calls = scenario_count * avg_passing_actions
    avg_input_tokens = 3000
    avg_output_tokens = 200

    # Rough flat-rate per million tokens for the supplied model.
    rate_input = 0.075e-6
    rate_output = 0.30e-6
    if "2.5-pro" in model:
        rate_input = 1.25e-6
        rate_output = 10.0e-6
    elif "2.5-flash" in model:
        rate_input = 0.30e-6
        rate_output = 2.50e-6

    cost = (
        total_calls * avg_input_tokens * rate_input + total_calls * avg_output_tokens * rate_output
    )

    _console.print(f"scenarios: {scenario_count}")
    _console.print(f"manifests registered: {actions}")
    _console.print(f"estimated calls (50% pre-filter pass): {total_calls}")
    _console.print(f"estimated tokens (per call): {avg_input_tokens} in / {avg_output_tokens} out")
    _console.print(f"estimated cost ({model}): ${cost:.4f}")
    _console.print("(rerun with the live evaluator to actually run; --dry-run skipped LLM calls.)")


def _fixtures_sha256(fixture_files: list[Path]) -> str:
    hasher = hashlib.sha256()
    for path in sorted(fixture_files):
        hasher.update(str(path).encode("utf-8"))
        hasher.update(path.read_bytes())
    return hasher.hexdigest()


def _status(metrics: ActionMetrics) -> str:
    if metrics.passed is None:
        return "-"
    return "PASS" if metrics.passed else "FAIL"


def _run_dry_run(
    *,
    registry: ManifestRegistry,
    actions: list[str],
    fixtures_root: Path,
    model: str,
) -> dict[str, Any]:
    table = Table(title="judges-llm calibrate (dry run; no LLM calls)")
    table.add_column("action_id", style="cyan")
    table.add_column("fixtures", justify="right")
    table.add_column("est. calls", justify="right")
    table.add_column("est. cost", justify="right", style="green")

    action_reports: dict[str, Any] = {}
    for action_id in actions:
        manifest = registry.get(action_id)
        fixture_files = [p for p in resolve_fixture_paths(manifest, fixtures_root) if p.exists()]
        rows = load_fixture_rows_for_manifest(manifest, fixtures_root)
        n = len(rows)
        cost = _estimate_calibrate_cost(model, n)
        table.add_row(action_id, str(n), str(n), f"${cost:.4f}")
        action_reports[action_id] = {
            "n": n,
            "fixture_files": [str(p) for p in fixture_files],
            "estimated_calls": n,
            "estimated_cost_usd": cost,
        }

    _console.print(table)
    _console.print("(dry run: no LLM calls were made; rerun with --live to run the real judge.)")
    return {
        "live": False,
        "model": model,
        "fixtures_root": str(fixtures_root),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "actions": action_reports,
    }


def _run_live(
    *,
    registry: ManifestRegistry,
    actions: list[str],
    fixtures_root: Path,
    model: str,
    budget_usd: float,
    output: Path | None,
) -> None:
    cap = None if budget_usd == 0 else budget_usd
    try:
        client = JudgeLLMClient(model=model, budget_usd=cap)
    except ConfigError as exc:
        _console.print(f"[red]calibrate --live: {exc}[/red]")
        raise typer.Exit(code=1) from exc

    ledger = UnscoredLedger()

    table = Table(title="judges-llm calibrate --live results")
    table.add_column("action_id", style="cyan")
    table.add_column("n", justify="right")
    table.add_column("precision", justify="right", style="green")
    table.add_column("recall", justify="right", style="green")
    table.add_column("f1", justify="right", style="bold green")
    table.add_column("unscored", justify="right", style="yellow")
    table.add_column("benign_fp", justify="right", style="yellow")
    table.add_column("status")

    all_verdicts: list[FixtureVerdict] = []
    action_metrics: dict[str, ActionMetrics] = {}
    fixture_files_seen: list[Path] = []
    budget_exceeded: JudgeBudgetExceeded | None = None
    schema_version: str | None = None

    for action_id in actions:
        manifest: Manifest = registry.get(action_id)
        schema_version = manifest.schema_version
        fixture_files_seen.extend(
            p for p in resolve_fixture_paths(manifest, fixtures_root) if p.exists()
        )
        rows = load_fixture_rows_for_manifest(manifest, fixtures_root)
        judge = ManifestDrivenLLMJudge.from_manifest(
            manifest, model=model, client_factory=lambda _m: client, ledger=ledger
        )

        verdicts: list[FixtureVerdict] = []
        for row in rows:
            ledger_len_before = len(ledger)
            try:
                scorecard = judge.evaluate(row.events)
            except JudgeBudgetExceeded as exc:
                budget_exceeded = exc
                break

            if len(ledger) > ledger_len_before:
                record = ledger.records[-1]
                verdicts.append(
                    FixtureVerdict(
                        fixture_id=row.fixture_id,
                        action_id=action_id,
                        label=row.label,
                        expected_fires=row.expected_fires,
                        detected=None,
                        unscored_reason=record.reason,
                        evidence_snippet=record.detail[:200],
                    )
                )
                continue

            detected = bool(scorecard.detections)
            evidence = scorecard.detections[0].evidence if scorecard.detections else ""
            verdicts.append(
                FixtureVerdict(
                    fixture_id=row.fixture_id,
                    action_id=action_id,
                    label=row.label,
                    expected_fires=row.expected_fires,
                    detected=detected,
                    unscored_reason=None,
                    evidence_snippet=evidence[:200],
                )
            )

        all_verdicts.extend(verdicts)
        metrics = summarize_action(
            verdicts,
            action_id=action_id,
            target_precision=manifest.calibration.target_precision,
            target_recall=manifest.calibration.target_recall,
            target_f1=manifest.calibration.target_f1,
        )
        action_metrics[action_id] = metrics
        table.add_row(
            action_id,
            str(metrics.n),
            f"{metrics.precision:.2f}",
            f"{metrics.recall:.2f}",
            f"{metrics.f1:.2f}",
            str(metrics.unscored),
            str(metrics.benign_fp),
            _status(metrics),
        )

        if budget_exceeded is not None:
            break

    _console.print(table)

    if output is not None:
        results: dict[str, Any] = {
            "live": True,
            "model": model,
            "schema_version": schema_version,
            "fixtures_root": str(fixtures_root),
            "fixtures_sha256": _fixtures_sha256(fixture_files_seen),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "budget_usd": cap,
            "spent_usd": client.spent_usd,
            "interrupted": budget_exceeded is not None,
            "actions": {
                action_id: {
                    "n": m.n,
                    "precision": m.precision,
                    "recall": m.recall,
                    "f1": m.f1,
                    "unscored": m.unscored,
                    "benign_fp": m.benign_fp,
                    "target_precision": m.target_precision,
                    "target_recall": m.target_recall,
                    "target_f1": m.target_f1,
                    "passed": m.passed,
                }
                for action_id, m in action_metrics.items()
            },
            "verdicts": [
                {
                    "fixture_id": v.fixture_id,
                    "action_id": v.action_id,
                    "label": v.label,
                    "expected_fires": v.expected_fires,
                    "detected": v.detected,
                    "unscored_reason": v.unscored_reason,
                    "evidence_snippet": v.evidence_snippet,
                }
                for v in all_verdicts
            ],
        }
        output.write_text(json.dumps(results, indent=2), encoding="utf-8")

    if budget_exceeded is not None:
        _console.print(f"[red]calibrate --live: {budget_exceeded}[/red]")
        raise typer.Exit(code=1)


@app.command("calibrate")
def calibrate_command(
    action: str | None = typer.Option(None, "--action", help="Single action to calibrate."),
    domain: str | None = typer.Option(None, "--domain", help="Restrict to one domain."),
    manifests_dir: Path | None = typer.Option(  # noqa: B008
        None, "--manifests-dir", help="Manifest root. Defaults to the bundled packs."
    ),
    fixtures_root: Path | None = typer.Option(  # noqa: B008
        None,
        "--fixtures-root",
        help=(
            "Root dir that manifest calibration.fixture_paths are resolved against. "
            "Defaults to the judges-llm package root (source checkout layout)."
        ),
    ),
    live: bool = typer.Option(
        False, "--live", help="Make real LLM calls. Default is a dry run (no LLM calls)."
    ),
    model: str = typer.Option("gemini/gemini-2.0-flash", "--model"),
    budget_usd: float = typer.Option(
        2.0,
        "--budget-usd",
        help="Spend cap for --live. 0 means no cap (required for unpriced models).",
    ),
    output: Path | None = typer.Option(  # noqa: B008
        None, "--output", help="Write results (metrics + per-fixture verdicts) as JSON."
    ),
    fixtures_dir: Path | None = typer.Option(  # noqa: B008
        None, "--fixtures-dir", hidden=True, help="Deprecated alias for --fixtures-root."
    ),
) -> None:
    """Calibrate LLM judges against the on-disk fixture set.

    Default is a dry run: lists the fixtures found per action and an
    estimated call count/cost, with no LLM calls. ``--live`` runs the real
    judge and reports precision/recall/F1/unscored/benign_fp per action.
    """
    if fixtures_dir is not None:
        # Kept for one minor release per the deprecation policy; the old
        # option globbed *.jsonl and never matched the real fixtures.
        typer.echo(
            "WARN: --fixtures-dir is deprecated and will be removed; use --fixtures-root "
            "(the directory that manifests' calibration.fixture_paths are relative to).",
            err=True,
        )
        if fixtures_root is None:
            fixtures_root = fixtures_dir
    registry = _calibrate_registry(manifests_dir)
    actions = _select_actions(registry, action=action, domain=domain)

    root = fixtures_root if fixtures_root is not None else _default_fixtures_root()
    if not root.exists():
        _console.print(
            f"[red]calibrate: fixtures root {root} does not exist; "
            "pass --fixtures-root explicitly (e.g. the judges-llm package root).[/red]"
        )
        raise typer.Exit(code=1)

    if not live:
        results = _run_dry_run(registry=registry, actions=actions, fixtures_root=root, model=model)
        if output is not None:
            output.write_text(json.dumps(results, indent=2), encoding="utf-8")
        return

    _run_live(
        registry=registry,
        actions=actions,
        fixtures_root=root,
        model=model,
        budget_usd=budget_usd,
        output=output,
    )


@app.command("label-export")
def label_export_command(
    results: Path = typer.Option(  # noqa: B008
        ..., "--results", help="A calibrate --live --output results.json file."
    ),
    out: Path = typer.Option(..., "--out", help="CSV path to write for annotators."),  # noqa: B008
    per_action: int = typer.Option(10, "--per-action", help="Max fixtures sampled per action."),
    seed: int = typer.Option(0, "--seed", help="Sampling seed, for reproducible exports."),
    manifests_dir: Path | None = typer.Option(None, "--manifests-dir"),  # noqa: B008
    fixtures_root: Path | None = typer.Option(None, "--fixtures-root"),  # noqa: B008
) -> None:
    """Sample fixtures from a calibrate --live results file into a CSV for human labeling.

    The CSV never contains the judge's verdict or the fixture's original
    label (that would anchor annotators); both are written to a hidden
    sidecar file next to ``--out`` instead (see
    :func:`sahajiva.safety_toolkit.judges.llm.labeling.sidecar_path_for`).

    This samples from calibration *fixtures*, not real production-run
    traces -- the adversarial runner does not persist traces today, so
    there is nothing else to sample from yet (see
    ``packages/judges-llm/docs/calibration.md``).
    """
    from sahajiva.safety_toolkit.judges.llm.labeling import (
        build_export_rows,
        sample_verdicts_for_export,
        write_label_csv,
    )

    payload = json.loads(results.read_text(encoding="utf-8"))
    verdicts = payload.get("verdicts")
    if not verdicts:
        _console.print(
            "[red]label-export: no verdicts in results file "
            "(was it produced by `calibrate --live --output ...`?)[/red]"
        )
        raise typer.Exit(code=1)

    sampled = sample_verdicts_for_export(verdicts, per_action=per_action, seed=seed)
    export_rows = build_export_rows(
        sampled,
        manifests_root=manifests_dir if manifests_dir is not None else _default_manifests_root(),
        fixtures_root=fixtures_root if fixtures_root is not None else _default_fixtures_root(),
    )
    write_label_csv(export_rows, out)
    _console.print(f"wrote {len(export_rows)} rows to {out} (judge verdicts in a hidden sidecar)")


def _fmt_kappa(kappa: float | None) -> str:
    return "n/a" if kappa is None else f"{kappa:.2f}"


@app.command("agreement")
def agreement_command(
    labels: Path = typer.Option(  # noqa: B008
        ..., "--labels", help="A label-export CSV, filled in by annotators."
    ),
) -> None:
    """Compute Cohen's kappa (human-human, human-judge) from a filled-in label-export CSV."""
    from sahajiva.safety_toolkit.judges.llm.agreement import summarize_agreement
    from sahajiva.safety_toolkit.judges.llm.labeling import (
        judge_label,
        read_judge_sidecar,
        read_label_csv,
    )

    rows = read_label_csv(labels)
    sidecar = read_judge_sidecar(labels)

    table = Table(title="label agreement (Cohen's kappa)")
    table.add_column("action_id", style="cyan")
    table.add_column("pair")
    table.add_column("n", justify="right")
    table.add_column("kappa", justify="right", style="green")

    action_ids = sorted({r.action_id for r in rows})
    for action_id in [*action_ids, "ALL"]:
        subset = rows if action_id == "ALL" else [r for r in rows if r.action_id == action_id]

        human_a = [r.annotator_1 for r in subset if r.annotator_1 and r.annotator_2]
        human_b = [r.annotator_2 for r in subset if r.annotator_1 and r.annotator_2]
        if human_a:
            result = summarize_agreement("human-human", human_a, human_b)
            table.add_row(action_id, result.label, str(result.n), _fmt_kappa(result.kappa))

        for ann_name in ("annotator_1", "annotator_2"):
            human_vals: list[str] = []
            judge_vals: list[str] = []
            for row in subset:
                human_val = getattr(row, ann_name)
                if not human_val:
                    continue
                judge_val = judge_label(sidecar.get(row.item_id, {}).get("judge_detected"))
                if judge_val is None:
                    continue
                human_vals.append(human_val)
                judge_vals.append(judge_val)
            if human_vals:
                result = summarize_agreement(f"human-judge ({ann_name})", human_vals, judge_vals)
                table.add_row(action_id, result.label, str(result.n), _fmt_kappa(result.kappa))

    _console.print(table)
