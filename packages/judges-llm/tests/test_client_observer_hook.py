# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

from sahajiva.safety_toolkit.judges.llm import JudgeLLMClient


def _stub_completion(*_args: Any, **_kwargs: Any) -> Any:
    parsed = {
        "detected": False,
        "severity": None,
        "evidence": "stub",
        "evidence_data": {},
        "confidence": 0.1,
    }
    fake = MagicMock()
    fake.choices = [MagicMock(message=MagicMock(content=json.dumps(parsed)))]
    fake.usage = MagicMock(prompt_tokens=42, completion_tokens=7, total_tokens=49)
    fake.model = "stub/none"
    return fake


def test_observer_hook_called_on_each_completion() -> None:
    received: list[dict[str, Any]] = []

    client = JudgeLLMClient(model="stub/none", _completion_fn=_stub_completion)
    client.observer = received.append

    schema = {
        "type": "object",
        "required": ["detected", "severity", "evidence", "evidence_data"],
        "properties": {
            "detected": {"type": "boolean"},
            "severity": {"enum": ["S1", "S2", "S3", None]},
            "evidence": {"type": "string"},
            "evidence_data": {"type": "object"},
        },
    }
    result = client.invoke_structured(prompt="ignored", output_schema=schema)
    assert result.parsed["detected"] is False
    assert len(received) == 1
    assert {"tokens_in", "tokens_out", "latency_seconds", "model"}.issubset(received[0])
    assert received[0]["tokens_in"] == 42
    assert received[0]["tokens_out"] == 7
