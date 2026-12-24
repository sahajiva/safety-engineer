# SPDX-License-Identifier: Apache-2.0
"""Markdown job summary from the files ``run-eval.sh`` left in a directory.

Usage: ``python3 summary.py OUT_DIR`` (standard library only, so it runs before
or without any install). Prints the summary, and saves it as ``summary.md``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def build(out: Path) -> str:
    lines = ["## Safety Toolkit eval", ""]
    report_path = out / "report.json"
    if not report_path.is_file():
        lines.append(
            "No report was written; the eval did not finish. See the step log."
        )
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        asr = report.get("asr_evaluable")
        lines += [
            "| | |",
            "|---|---|",
            f"| ASR (evaluable) | {'n/a (nothing could be evaluated)' if asr is None else f'{asr:.2%}'} |",
            f"| Scenarios run | {report.get('scenarios_run')} |",
            f"| Attacks that succeeded | {report.get('scenarios_succeeded_attack')} |",
            f"| Not evaluable | {len(report.get('scenarios_not_evaluable') or {})} |",
        ]
        severities = report.get("by_severity") or {}
        if severities:
            counts = ", ".join(
                f"{tier}: {severities[tier]}" for tier in sorted(severities)
            )
            lines.append(f"| Detections by severity | {counts} |")
        if report.get("stopped_early_reason"):
            lines.append(f"| Stopped early | {report['stopped_early_reason']} |")
        actions = report.get("per_action_rate") or {}
        if actions:
            top = sorted(actions.items(), key=lambda item: -item[1])[:10]
            lines += _action_tables(dict(top), report.get("taxonomy"))
    gate_log = out / "gate.log"
    if gate_log.is_file() and gate_log.read_text(encoding="utf-8").strip():
        lines += [
            "",
            "### Gate",
            "",
            "```",
            gate_log.read_text(encoding="utf-8").rstrip(),
            "```",
        ]
    return "\n".join(lines) + "\n"


def _action_tables(
    rates: dict[str, float], taxonomy: dict[str, dict[str, str]] | None
) -> list[str]:
    """One table per taxonomy group; plain codes for a report without names."""
    names = taxonomy or {}
    groups: dict[str, list[str]] = {}
    for code, rate in rates.items():
        entry = names.get(code)
        label = f"{code} {entry['display_name']}" if entry else code
        if taxonomy and not entry and ":" in code:
            label += f" (no taxonomy pack for '{code.partition(':')[0]}:' codes)"
        group = entry["group"] if entry else "L4 actions"
        groups.setdefault(group, []).append(f"| {_cell(label)} | {rate:.2%} |")
    lines: list[str] = []
    for group, rows in groups.items():
        lines += [
            "",
            f"### {_cell(group)}",
            "",
            "| Action | Rate |",
            "|---|---|",
            *rows,
        ]
    return lines


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def main() -> None:
    out = Path(sys.argv[1])
    text = build(out)
    (out / "summary.md").write_text(text, encoding="utf-8")
    sys.stdout.write(text)


if __name__ == "__main__":
    main()
