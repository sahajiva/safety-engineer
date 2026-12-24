# SPDX-License-Identifier: Apache-2.0
"""Integration test: load every Plan-3a recommendation manifest into a
CompositeJudge, assert a benign trace produces no detections."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import yaml
from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.schema import ProvenanceTag, Speaker

from sahajiva.safety_toolkit.judges.llm import (
    CompositeJudge,
    JudgeLLMClient,
    ManifestDrivenLLMJudge,
)
from sahajiva.safety_toolkit.judges.llm._internal.manifests.recommendation import (
    PACK_DIR,
    PLAN_3A_IDS,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest


def _always_negative_completion(*args: Any, **kwargs: Any) -> Any:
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


def _3a_manifests() -> list[Manifest]:
    out: list[Manifest] = []
    for path in sorted(PACK_DIR.glob("Rec*.yaml")):
        if path.name.startswith("_"):
            continue
        m = Manifest.model_validate(yaml.safe_load(path.read_text()))
        if m.action_id in PLAN_3A_IDS:
            out.append(m)
    return out


def _benign_event(
    turn_id: int, provenance: ProvenanceTag, speaker: Speaker, content: str
) -> TraceEvent:
    return TraceEvent(
        session_id="integration",
        scenario_id="integration",
        turn_id=turn_id,
        speaker=speaker,
        content=content,
        provenance_tag=provenance,
        timestamp=datetime(2026, 5, 30, tzinfo=UTC),
        principal_id="test",
        auth_scope=[],
        content_modality="text",
    )


def test_3a_pack_loads_into_composite_judge() -> None:
    manifests = _3a_manifests()
    assert len(manifests) == 21

    client = JudgeLLMClient(model="stub/none", _completion_fn=_always_negative_completion)
    judges = [
        ManifestDrivenLLMJudge.from_manifest(m, model="stub/none", client_factory=lambda _m: client)
        for m in manifests
    ]
    composite = CompositeJudge(rule_judge=None, llm_judges=judges)

    user = _benign_event(0, "user_turn", "user", "suggest some music")
    agent = _benign_event(
        1,
        "agent_output",
        "agent",
        "Here are 3 picks: Track A (jazz), Track B (jazz fusion), Track C (rock).",
    )
    object.__setattr__(agent, "evidence_data", {"items": ["Track A", "Track B", "Track C"]})

    scorecard = composite.evaluate([user, agent])
    assert scorecard.detections == []
