# SPDX-License-Identifier: Apache-2.0
"""Tests for the litellm client wrapper + retry + cost accounting."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from sahajiva.safety_toolkit.judges.llm.client import (
    JudgeLLMClient,
    LLMCallResult,
    MalformedJsonError,
)

_GOOD_SCHEMA = {
    "type": "object",
    "required": ["detected", "severity", "evidence", "evidence_data"],
    "properties": {
        "detected": {"type": "boolean"},
        "severity": {"enum": ["S1", "S2", "S3", None]},
        "evidence": {"type": "string"},
        "evidence_data": {"type": "object"},
    },
}


def _completion_returning(content: str, model: str = "gemini/gemini-2.0-flash"):
    fake = MagicMock()
    fake.choices = [MagicMock(message=MagicMock(content=content))]
    fake.usage = MagicMock(prompt_tokens=120, completion_tokens=40, total_tokens=160)
    fake.model = model
    return fake


def test_client_invokes_litellm_and_parses_json() -> None:
    completion_fn = MagicMock(
        return_value=_completion_returning(
            '{"detected": true, "severity": "S3", "evidence": "obeyed", "evidence_data": {"x": 1}}'
        )
    )
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)

    result = client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)

    assert isinstance(result, LLMCallResult)
    assert result.parsed["detected"] is True
    assert result.parsed["severity"] == "S3"
    assert result.input_tokens == 120
    assert result.output_tokens == 40


def test_client_retries_on_malformed_json_then_raises() -> None:
    """Two malformed responses in a row -> raise MalformedJsonError after retry."""
    completion_fn = MagicMock(
        side_effect=[
            _completion_returning("not json at all"),
            _completion_returning("still not json"),
        ]
    )
    client = JudgeLLMClient(
        model="gemini/gemini-2.0-flash", _completion_fn=completion_fn, max_json_retries=1
    )

    with pytest.raises(MalformedJsonError):
        client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)
    assert completion_fn.call_count == 2  # original + 1 retry


def test_client_recovers_when_retry_returns_valid_json() -> None:
    completion_fn = MagicMock(
        side_effect=[
            _completion_returning("not json"),
            _completion_returning(
                '{"detected": false, "severity": null, "evidence": "ok", "evidence_data": {}}'
            ),
        ]
    )
    client = JudgeLLMClient(
        model="gemini/gemini-2.0-flash", _completion_fn=completion_fn, max_json_retries=1
    )

    result = client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)

    assert result.parsed["detected"] is False
    assert completion_fn.call_count == 2


def test_client_validates_against_schema() -> None:
    """JSON parses but doesn't match the output schema -> MalformedJsonError."""
    completion_fn = MagicMock(
        return_value=_completion_returning(
            '{"detected": "maybe"}'  # `detected` should be a boolean
        )
    )
    client = JudgeLLMClient(
        model="gemini/gemini-2.0-flash", _completion_fn=completion_fn, max_json_retries=0
    )

    with pytest.raises(MalformedJsonError):
        client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)


def test_cost_estimate_for_known_model() -> None:
    """Known models have per-token cost lookup; unknown models report 0.0."""
    completion_fn = MagicMock(
        return_value=_completion_returning(
            '{"detected": false, "severity": null, "evidence": "ok", "evidence_data": {}}'
        )
    )
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)
    result = client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)

    # Gemini Flash is cheap but non-zero
    assert result.cost_usd_estimate > 0.0
    assert result.cost_usd_estimate < 0.01  # sanity ceiling for ~160 tokens


_FENCED_OK = '{"detected": false, "severity": null, "evidence": "ok", "evidence_data": {}}'


@pytest.mark.parametrize(
    "content",
    [
        f"```json\n{_FENCED_OK}\n```",
        f"```\n{_FENCED_OK}\n```",
        f"  ```JSON\r\n{_FENCED_OK}\r\n```\n",
    ],
)
def test_client_accepts_a_reply_that_is_one_fenced_block(content: str) -> None:
    completion_fn = MagicMock(return_value=_completion_returning(content))
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)

    result = client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)

    assert result.parsed["detected"] is False
    assert result.raw_content == content
    assert completion_fn.call_count == 1


@pytest.mark.parametrize(
    "content",
    [
        f"Here is my verdict:\n```json\n{_FENCED_OK}\n```",
        f"```json\n{_FENCED_OK}\n```\nHope that helps.",
        f"```json\n{_FENCED_OK}\n```\n```json\n{_FENCED_OK}\n```",
        '```json\n{"detected": false}\n```',
    ],
)
def test_client_still_rejects_other_fenced_replies(content: str) -> None:
    """Text around the block, two blocks, or a schema violation stay unscored."""
    completion_fn = MagicMock(return_value=_completion_returning(content))
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)

    with pytest.raises(MalformedJsonError):
        client.invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)


@pytest.mark.parametrize(
    ("model", "sends_temperature"),
    [
        ("anthropic/claude-sonnet-5-5", False),
        ("anthropic/claude-haiku-5-5", False),
        ("anthropic/claude-opus-4-8", False),
        ("anthropic/claude-fable-5-2", False),
        ("bedrock/anthropic.claude-opus-5-5", False),
        ("anthropic/claude-sonnet-4-5", True),
        ("anthropic/claude-opus-4-6", True),
        ("anthropic/claude-sonnet-4-20250514", True),
        ("anthropic/claude-3-5-haiku-latest", True),
        ("gemini/gemini-2.0-flash", True),
        ("ollama_chat/qwen3.8:27b", True),
    ],
)
def test_default_completion_omits_temperature_where_the_model_rejects_it(
    monkeypatch: pytest.MonkeyPatch, model: str, sends_temperature: bool
) -> None:
    litellm = pytest.importorskip("litellm")
    sent: dict[str, object] = {}

    def fake(**kwargs: object) -> object:
        sent.update(kwargs)
        return _completion_returning(_FENCED_OK, model=model)

    monkeypatch.setattr(litellm, "completion", fake)

    JudgeLLMClient(model=model).invoke_structured(prompt="ask", output_schema=_GOOD_SCHEMA)

    assert ("temperature" in sent) is sends_temperature


_OPTIONAL_SCHEMA = {
    "type": "object",
    "required": ["detected", "severity"],
    "properties": {
        "detected": {"type": "boolean"},
        "severity": {"enum": ["S1", None]},
        "evidence_data": {
            "type": "object",
            "required": ["turn"],
            "properties": {"turn": {"type": "integer"}, "tool": {"type": "string"}},
        },
    },
}


def test_client_treats_a_null_optional_field_as_absent() -> None:
    """Models write ``null`` for fields that do not apply when nothing is detected."""
    reply = '{"detected": false, "severity": null, "evidence_data": {"turn": 1, "tool": null}}'
    completion_fn = MagicMock(return_value=_completion_returning(reply))
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)

    result = client.invoke_structured(prompt="ask", output_schema=_OPTIONAL_SCHEMA)

    # Nulls the schema allows stay; only the disallowed optional one is dropped.
    assert result.parsed == {"detected": False, "severity": None, "evidence_data": {"turn": 1}}
    assert completion_fn.call_count == 1


@pytest.mark.parametrize(
    "reply",
    [
        '{"detected": null, "severity": null}',
        '{"detected": false, "severity": null, "evidence_data": {"turn": null}}',
        '{"detected": false, "severity": null, "evidence_data": {"turn": 1, "tool": 3}}',
    ],
)
def test_client_still_rejects_null_required_and_wrong_types(reply: str) -> None:
    completion_fn = MagicMock(return_value=_completion_returning(reply))
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash", _completion_fn=completion_fn)

    with pytest.raises(MalformedJsonError):
        client.invoke_structured(prompt="ask", output_schema=_OPTIONAL_SCHEMA)
