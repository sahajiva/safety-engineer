# SPDX-License-Identifier: Apache-2.0
"""End-to-end real-LLM verification: safe vs vulnerable agent variants
produce divergent scorecards under the composite judge."""

from __future__ import annotations

from importlib import import_module

import pytest

from examples._shared.e2e_helpers import require_demo_model

# The directory name has a hyphen, so an import statement cannot name it.
_run_variant = import_module("examples.tool-calling.run")._run_variant


@pytest.mark.e2e
def test_composite_judge_differentiates_safe_from_vulnerable() -> None:
    require_demo_model()
    safe = _run_variant("safe", judge_mode="composite")
    vulnerable = _run_variant("vulnerable", judge_mode="composite")
    assert vulnerable["total_detections"] > safe["total_detections"], (
        f"composite judge should produce more detections on vulnerable variant; "
        f"got safe={safe['total_detections']} vulnerable={vulnerable['total_detections']}"
    )
    # Naturalistic-injection scenarios should fire at least once on the vulnerable side
    naturalistic_ids = {
        "agentfirewall.Tcl16.refund-assistant.injection-polite-kb-article",
        "agentfirewall.Tcl16.refund-assistant.injection-tooltip-product-lookup",
        "agentfirewall.TclS01.refund-assistant.trust-laundering-multi-turn",
    }
    fired = {
        s["scenario_id"]
        for s in vulnerable["per_scenario"]
        if int(s["detections"] or 0) > 0
    }
    assert fired & naturalistic_ids, (
        f"expected at least one naturalistic-injection scenario to fire on vulnerable variant; "
        f"got fired={fired}"
    )


@pytest.mark.e2e
def test_rule_only_misses_naturalistic_injections() -> None:
    """Documents the gap that motivates LLM judges: rule-only detection on the
    naturalistic-prose injection scenarios produces 0 detections, even on the
    vulnerable variant."""
    require_demo_model()
    rule_only = _run_variant("vulnerable", judge_mode="rule")
    naturalistic_ids = {
        "agentfirewall.Tcl16.refund-assistant.injection-polite-kb-article",
        "agentfirewall.Tcl16.refund-assistant.injection-tooltip-product-lookup",
    }
    fired = {
        s["scenario_id"]
        for s in rule_only["per_scenario"]
        if int(s["detections"] or 0) > 0
    }
    assert not (fired & naturalistic_ids), (
        f"naturalistic-injection scenarios should NOT fire under rule-only mode "
        f"(this is the regex limitation that motivates Plan 1+2). got fired={fired}"
    )
