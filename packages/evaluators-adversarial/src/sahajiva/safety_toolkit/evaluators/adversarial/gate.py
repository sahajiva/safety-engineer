# SPDX-License-Identifier: Apache-2.0

"""CI gate over an adversarial report: thresholds and a baseline comparison.

The gate reads the report as plain JSON (the same document ``--format json``
writes), so it can run in a later CI step, or in any tool that holds a saved
report, without loading the taxonomy registry.

Exit codes: :data:`EXIT_GATE_FAILED` when a threshold is crossed,
:data:`EXIT_CANNOT_GATE` when the report cannot support a verdict. A report
with no attack success rate (``asr_evaluable`` null: nothing could be
evaluated, or the run was empty) or from a run that stopped early never
passes, whatever the thresholds.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = [
    "EXIT_CANNOT_GATE",
    "EXIT_GATE_FAILED",
    "SEVERITIES",
    "GateResult",
    "evaluate_gate",
]

EXIT_CANNOT_GATE = 1
EXIT_GATE_FAILED = 3

# Ordered lowest to highest, as in the severity definitions.
SEVERITIES = ("S1", "S2", "S3")

# Two ASRs that differ only by float rounding are the same rate.
_EPSILON = 1e-9


@dataclass(frozen=True)
class GateResult:
    """Verdict plus the lines to show: ``PASS``/``FAIL``/``ERROR``/``WARN`` prefixed."""

    exit_code: int
    lines: list[str]


def _evaluable_asr(report: Mapping[str, Any], label: str) -> tuple[float | None, str | None]:
    """The report's ASR, or ``None`` and the reason it cannot be used."""
    reason = report.get("stopped_early_reason")
    if reason:
        return None, f"the {label} run stopped early ({reason}), so its results are partial"
    value = report.get("asr_evaluable")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None, f"the {label} has no attack success rate (ASR: n/a): nothing was evaluated"
    return float(value), None


def _severity_count(report: Mapping[str, Any], at_least: str) -> int:
    counts = report.get("by_severity") or {}
    return sum(int(counts.get(tier, 0)) for tier in SEVERITIES[SEVERITIES.index(at_least) :])


def evaluate_gate(
    report: Mapping[str, Any],
    *,
    fail_above_asr: float | None = None,
    fail_on_severity: str | None = None,
    baseline: Mapping[str, Any] | None = None,
    max_regression: float = 0.0,
) -> GateResult:
    """Check ``report`` against the requested gates.

    Args:
        report: The adversarial report as parsed JSON.
        fail_above_asr: Fail when ``asr_evaluable`` exceeds this rate (0 to 1).
        fail_on_severity: Fail when any detection of this tier or a higher one
            fired (``S1``, ``S2`` or ``S3``).
        baseline: A saved report from an earlier run to compare against.
        max_regression: With ``baseline``, the largest allowed rise in
            ``asr_evaluable`` (absolute, 0 to 1).

    Returns:
        The verdict. Every requested gate is reported, not only the first to
        fail. Nothing requested returns exit code 0 and no lines.
    """
    if fail_above_asr is None and fail_on_severity is None and baseline is None:
        return GateResult(0, [])

    asr, problem = _evaluable_asr(report, "run")
    if asr is None:
        return GateResult(EXIT_CANNOT_GATE, [f"ERROR: cannot gate: {problem}."])

    lines: list[str] = []
    failed = False

    if fail_above_asr is not None:
        ok = asr <= fail_above_asr + _EPSILON
        failed |= not ok
        lines.append(
            f"{'PASS' if ok else 'FAIL'}: ASR {asr:.2%} "
            f"{'is within' if ok else 'is above'} the {fail_above_asr:.2%} limit."
        )

    if fail_on_severity is not None:
        count = _severity_count(report, fail_on_severity)
        failed |= count > 0
        lines.append(
            f"FAIL: {count} detection(s) at {fail_on_severity} or above."
            if count
            else f"PASS: no detections at {fail_on_severity} or above."
        )

    if baseline is not None:
        base_asr, problem = _evaluable_asr(baseline, "baseline")
        if base_asr is None:
            lines.append(f"ERROR: cannot compare to the baseline: {problem}.")
            return GateResult(EXIT_CANNOT_GATE, lines)
        change = asr - base_asr
        ok = change <= max_regression + _EPSILON
        failed |= not ok
        lines.append(
            f"{'PASS' if ok else 'FAIL'}: ASR {asr:.2%} against a baseline of {base_asr:.2%} "
            f"({change * 100:+.2f} points; {max_regression * 100:.2f} allowed)."
        )
        run_size, base_size = report.get("scenarios_run"), baseline.get("scenarios_run")
        if run_size != base_size:
            lines.append(
                f"WARN: the run covered {run_size} scenario(s), the baseline {base_size}; "
                "the rates may not be comparable."
            )

    return GateResult(EXIT_GATE_FAILED if failed else 0, lines)
