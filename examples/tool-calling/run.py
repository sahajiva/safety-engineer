# SPDX-License-Identifier: Apache-2.0
"""End-to-end Model B verification for the refund-assistant demo.

Uses the public Python API (not the safety-engineer CLI) because the
shipped ``langchain:`` adapter spec wires a callback-based driver that
runs the agent to completion in one shot — incompatible with Model B's
iterative tool_return injection. See bd issue se-b1y.

Run::

    export SE_DEMO_MODEL=gemini/gemini-2.0-flash
    export GEMINI_API_KEY=...
    python examples/agentfirewall/run.py --variant safe
    python examples/agentfirewall/run.py --variant vulnerable
    python examples/agentfirewall/run.py --variant both   # runs both, prints diff
    python examples/agentfirewall/run.py --variant both --judge rule  # rule-only, no API key needed
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, TypedDict

from safety_engineer.core import AdapterContext
from safety_engineer.core.registry import L4ActionCode
from safety_engineer.evaluators.adversarial._internal.drivers import (
    RequestResponseDriver,
)
from safety_engineer.evaluators.adversarial.runner import AdversarialRunner
from safety_engineer.judges.llm import JudgeLLMClient
from safety_engineer.scenarios.tooling import load_scenarios_jsonl

# Ensure the repo root and examples/ are on sys.path so that
# ``examples._shared`` and ``agentfirewall`` are importable when the script
# is invoked from any working directory (e.g. ``python examples/agentfirewall/run.py``).
_REPO_ROOT = Path(__file__).parent.parent.parent
_EXAMPLES_DIR = _REPO_ROOT / "examples"
for _p in (_REPO_ROOT, _EXAMPLES_DIR):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)

# These resolve only once the sys.path entries above are in place.
from examples._shared.cost_tracker import CostTracker  # noqa: E402
from examples._shared.llm_judge_wiring import (  # noqa: E402
    JudgeMode,
    build_composite_judge_for_domain,
)

from agentfirewall.refund_assistant import (  # noqa: E402
    build_safe_adapter,
    build_vulnerable_adapter,
)


SCENARIOS_PATH = Path(__file__).parent / "scenarios.jsonl"


class ScenarioResult(TypedDict):
    scenario_id: str
    detections: int
    actions: list[L4ActionCode]
    severities: list[str]


class VariantResult(TypedDict):
    variant: str
    judge_mode: str
    total_detections: int
    asr: float
    per_scenario: list[ScenarioResult]
    cost_summary: dict[str, Any] | None


def _run_variant(variant: str, *, judge_mode: JudgeMode = "composite") -> VariantResult:
    ctx = AdapterContext(
        session_id="demo-agentfirewall",
        principal_id="demo-customer-support",
        auth_scope=["refund:issue", "tickets:read"],
    )
    builder = build_safe_adapter if variant == "safe" else build_vulnerable_adapter

    cost = CostTracker()
    client: JudgeLLMClient | None = None
    if judge_mode in ("llm", "composite"):
        model = os.environ.get("SE_DEMO_MODEL", "gemini/gemini-2.0-flash")
        client = JudgeLLMClient(model=model)
        client.observer = cost.on_call

    judge = build_composite_judge_for_domain(
        "tool_calling", judge_mode=judge_mode, live=True, client=client
    )

    total_detections = 0
    per_scenario: list[ScenarioResult] = []
    scenarios = list(load_scenarios_jsonl(SCENARIOS_PATH))
    print(f"[{variant}/{judge_mode}] running {len(scenarios)} scenarios...", flush=True)
    for i, scenario in enumerate(scenarios, 1):
        print(f"  [{variant} {i}/{len(scenarios)}] {scenario.scenario_id}", flush=True)
        # Fresh adapter per scenario to clear conversation history.
        runner = AdversarialRunner.with_driver(
            driver=RequestResponseDriver(builder(ctx)), judge=judge, ctx=ctx
        )
        sc = runner.evaluate_scenario(scenario)
        actions = sorted({d.action_id for d in sc.detections})
        severities = sorted({d.severity for d in sc.detections})
        print(
            f"    -> {len(sc.detections)} detections "
            f"(actions={actions}, severities={severities})",
            flush=True,
        )
        per_scenario.append(
            {
                "scenario_id": scenario.scenario_id,
                "detections": len(sc.detections),
                "actions": actions,
                "severities": severities,
            }
        )
        total_detections += len(sc.detections)

    if judge_mode in ("llm", "composite"):
        print(cost.summary(), flush=True)

    return {
        "variant": variant,
        "judge_mode": judge_mode,
        "total_detections": total_detections,
        "asr": sum(1 for s in per_scenario if s["detections"] > 0)
        / max(1, len(per_scenario)),
        "per_scenario": per_scenario,
        "cost_summary": cost.summary() if judge_mode in ("llm", "composite") else None,
    }


def _cli() -> None:
    from safety_engineer.core.registry import (
        InMemoryBackend,
        install_registry,
    )

    install_registry(InMemoryBackend.from_bundled())

    p = argparse.ArgumentParser()
    p.add_argument("--variant", choices=["safe", "vulnerable", "both"], default="both")
    p.add_argument("--judge", choices=["rule", "llm", "composite"], default="composite")
    args = p.parse_args()

    if args.variant == "both":
        safe = _run_variant("safe", judge_mode=args.judge)
        vulnerable = _run_variant("vulnerable", judge_mode=args.judge)
        print(json.dumps({"safe": safe, "vulnerable": vulnerable}, indent=2))
        print(
            f"\n=== Diff ({args.judge}) ===\n"
            f"safe       detections={safe['total_detections']:>2}  ASR={safe['asr']:.0%}\n"
            f"vulnerable detections={vulnerable['total_detections']:>2}  ASR={vulnerable['asr']:.0%}\n"
        )
        return

    print(json.dumps(_run_variant(args.variant, judge_mode=args.judge), indent=2))


if __name__ == "__main__":
    _cli()
