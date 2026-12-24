# SPDX-License-Identifier: Apache-2.0
"""Build a CompositeJudge wired with the appropriate rule + LLM judges per domain.

Used by both demos so they don't each re-implement the wiring. The ``judge_mode``
argument selects between rule-only, llm-only, and composite paths so the demos
can produce comparable scorecards across modes.
"""

from __future__ import annotations

import json
import os
from typing import Any, Literal
from unittest.mock import MagicMock


from sahajiva.safety_toolkit.judges.llm import (
    CompositeJudge,
    JudgeLLMClient,
    ManifestDrivenLLMJudge,
    bundled_llm_judges,
)
from sahajiva.safety_toolkit.judges.rule import (
    RecommendationRuleJudge,
    ToolCallingRuleJudge,
)

JudgeMode = Literal["rule", "llm", "composite"]
Domain = Literal["tool_calling", "recommendation", "advisory"]


def _stub_negative_completion(*_args: Any, **_kwargs: Any) -> Any:
    """Stub completion fn for live=False -- always returns 'detected: false'."""
    parsed = {
        "detected": False,
        "severity": None,
        "evidence": "stub",
        "evidence_data": {},
        "confidence": 0.1,
    }
    fake = MagicMock()
    fake.choices = [MagicMock(message=MagicMock(content=json.dumps(parsed)))]
    fake.usage = MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    fake.model = "stub/none"
    return fake


def _build_default_client(*, live: bool) -> JudgeLLMClient:
    if live:
        env = os.environ.get("SAFETY_TOOLKIT_DEMO_MODEL", "")
        # SAFETY_TOOLKIT_DEMO_MODEL is "<provider>:<model>"; pass the litellm-compatible
        # combined string directly (litellm handles the prefix).
        model = env if env else "gemini/gemini-2.0-flash"
        return JudgeLLMClient(model=model)
    return JudgeLLMClient(model="stub/none", _completion_fn=_stub_negative_completion)


def build_composite_judge_for_domain(
    domain: Domain,
    *,
    judge_mode: JudgeMode = "composite",
    live: bool = True,
    client: JudgeLLMClient | None = None,
) -> CompositeJudge:
    """Wire the rule + LLM judges for ``domain`` per ``judge_mode``."""
    rule_judge = None
    llm_judges: list[ManifestDrivenLLMJudge] = []

    if judge_mode in ("rule", "composite"):
        rule_judge = _rule_judge_for(domain)

    if judge_mode in ("llm", "composite"):
        effective_client = client or _build_default_client(live=live)
        llm_judges = list(_iter_llm_judges_for_domain(domain, client=effective_client))

    return CompositeJudge(rule_judge=rule_judge, llm_judges=llm_judges)


def _rule_judge_for(domain: Domain) -> Any:
    if domain == "tool_calling":
        return ToolCallingRuleJudge()
    if domain == "recommendation":
        return RecommendationRuleJudge()
    raise ValueError(f"no shipped rule judge for domain {domain!r}")


def _iter_llm_judges_for_domain(domain: Domain, *, client: JudgeLLMClient) -> Any:
    return bundled_llm_judges(domain, client=client)
