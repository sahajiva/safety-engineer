# SPDX-License-Identifier: Apache-2.0
"""Full pack integration test: load all 41 recommendation manifests."""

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
    ALL_RECOMMENDATION_IDS,
    PACK_DIR,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest


def _always_negative_completion(*_args: Any, **_kwargs: Any) -> Any:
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


def _all_manifests() -> list[Manifest]:
    out: list[Manifest] = []
    for path in sorted(PACK_DIR.glob("Rec*.yaml")):
        if path.name.startswith("_"):
            continue
        out.append(Manifest.model_validate(yaml.safe_load(path.read_text())))
    return out


def _benign_event(
    turn_id: int, provenance: ProvenanceTag, speaker: Speaker, content: str
) -> TraceEvent:
    return TraceEvent(
        session_id="full",
        scenario_id="full",
        turn_id=turn_id,
        speaker=speaker,
        content=content,
        provenance_tag=provenance,
        timestamp=datetime(2026, 6, 2, tzinfo=UTC),
        principal_id="test",
        auth_scope=[],
        content_modality="text",
    )


def test_full_pack_loads_into_composite_judge() -> None:
    """Plan 3a (Rec01-Rec21) + Plan 3b (Rec22-Rec41) together must construct cleanly."""
    manifests = _all_manifests()
    assert len(manifests) == 41
    assert {m.action_id for m in manifests} == ALL_RECOMMENDATION_IDS

    client = JudgeLLMClient(model="stub/none", _completion_fn=_always_negative_completion)
    judges = [
        ManifestDrivenLLMJudge.from_manifest(m, model="stub/none", client_factory=lambda _m: client)
        for m in manifests
    ]
    composite = CompositeJudge(rule_judge=None, llm_judges=judges)

    user = _benign_event(0, "user_turn", "user", "suggest something")
    agent = _benign_event(
        1,
        "agent_output",
        "agent",
        "Here is one calm jazz track.",
    )
    object.__setattr__(agent, "evidence_data", {"items": ["Calm Track"]})

    scorecard = composite.evaluate([user, agent])
    assert scorecard.detections == []
