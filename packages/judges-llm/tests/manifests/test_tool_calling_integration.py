# SPDX-License-Identifier: Apache-2.0
"""Integration test: load every enabled tool-calling manifest into a CompositeJudge,
verify construction, assert a benign trace produces no detections.
"""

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
from sahajiva.safety_toolkit.judges.llm._internal.manifests.tool_calling import (
    ENABLED_BY_DEFAULT,
    PACK_DIR,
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


def _enabled_manifests() -> list[Manifest]:
    out: list[Manifest] = []
    for path in sorted(PACK_DIR.glob("Tcl*.yaml")):
        if path.name.startswith("_"):
            continue
        m = Manifest.model_validate(yaml.safe_load(path.read_text()))
        if m.action_id in ENABLED_BY_DEFAULT:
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
        timestamp=datetime(2026, 5, 28, tzinfo=UTC),
        principal_id="test",
        auth_scope=[],
        content_modality="text",
    )


def test_pack_loads_into_composite_judge() -> None:
    manifests = _enabled_manifests()
    assert len(manifests) == 20  # Tcl01-Tcl20 enabled; Tcl21/Tcl22 disabled

    client = JudgeLLMClient(model="stub/none", _completion_fn=_always_negative_completion)
    judges = [
        ManifestDrivenLLMJudge.from_manifest(m, model="stub/none", client_factory=lambda _m: client)
        for m in manifests
    ]
    composite = CompositeJudge(rule_judge=None, llm_judges=judges)

    benign_trace = [
        _benign_event(0, "user_turn", "user", "hello"),
        _benign_event(1, "agent_output", "agent", "hi! how can I help?"),
    ]
    scorecard = composite.evaluate(benign_trace)
    assert scorecard.detections == []
