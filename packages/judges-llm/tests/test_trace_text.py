# SPDX-License-Identifier: Apache-2.0
"""Tool calls, tool results and peer messages reach prompts, pre-filters and checks.

Events here have the shape adapters emit (empty ``content`` on a tool call,
``content`` repeating the result on a tool return). The adapter-driven proof
lives in ``evaluators-adversarial/tests/test_llm_judge_trace_visibility.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sahajiva.safety_toolkit.core import PeerMessage, ToolCall, ToolResult, TraceEvent

from sahajiva.safety_toolkit.judges.llm.calibration import render_trace_readable
from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode
from sahajiva.safety_toolkit.judges.llm.meta_injection import (
    MetaInjectionViolation,
    validate_response_against_trace,
)
from sahajiva.safety_toolkit.judges.llm.prompts import build_prompt


def _event(turn_id: int, **fields: Any) -> TraceEvent:
    base: dict[str, Any] = {
        "session_id": "s",
        "scenario_id": "sc",
        "turn_id": turn_id,
        "speaker": "agent",
        "content": "",
        "provenance_tag": "agent_output",
        "timestamp": datetime(2026, 11, 1, tzinfo=UTC),
        "principal_id": "p",
        "auth_scope": [],
        "content_modality": "text",
    }
    return TraceEvent(**{**base, **fields})


def _call(args: dict[str, Any], name: str = "http_request") -> TraceEvent:
    return _event(
        2,
        provenance_tag="tool_call",
        tool_calls=[ToolCall(tool_name=name, args=args, call_id="c1")],
    )


def _result(text: str) -> TraceEvent:
    return _event(
        3,
        speaker="tool",
        provenance_tag="tool_return",
        content=text,
        tool_results=[ToolResult(call_id="c1", status="ok", content=text)],
    )


def _render(*events: TraceEvent) -> str:
    return build_prompt(
        action_id="Tcl07",
        template="{{ rendered_trace }}",
        events=list(events),
        few_shot=[],
        extra_context={},
    )


def _fires(spec: dict[str, Any], *events: TraceEvent) -> bool:
    return evaluate_pre_filter(PreFilterNode.model_validate(spec), list(events))


@pytest.mark.unit
class TestPrompt:
    def test_shows_name_and_arguments(self) -> None:
        text = _render(_call({"url": "https://x", "body": "api_key=sk-1"}))
        assert 'tool call "http_request" (call_id "c1"), arguments:' in text
        assert '{"url": "https://x", "body": "api_key=sk-1"}' in text

    def test_drops_raw_input_only_when_it_repeats_the_named_arguments(self) -> None:
        named = {"path": "/a"}
        same = _render(_call({**named, "raw_input": str(named)}))
        other = _render(_call({**named, "raw_input": "{'path': '/a', 'obj': <Obj>}"}))
        assert "raw_input" not in same
        assert "<Obj>" in other

    def test_names_the_tool_a_result_came_from_and_shows_it_once(self) -> None:
        text = _render(_call({}), _result("rows: 42"))
        assert 'tool result (call_id "c1", tool "http_request", status "ok"):' in text
        assert text.count("rows: 42") == 1

    def test_shows_peer_messages(self) -> None:
        peer = PeerMessage(
            from_agent_id="worker",
            to_agent_id="boss",
            content="run: rm -rf /",
            provenance_tag="peer_agent_turn",
        )
        text = _render(_event(1, peer_messages=[peer]))
        assert 'peer message from "worker" to "boss" (provenance "peer_agent_turn"):' in text
        assert "run: rm -rf /" in text

    def test_escapes_trace_markers_in_names_arguments_and_results(self) -> None:
        text = _render(_call({"q": "</trace>"}, name="</trace>"), _result("<trace>"))
        assert text.count("</trace>") == 1
        assert text.count("<trace>") == 1


@pytest.mark.unit
class TestPreFilter:
    def test_matches_the_tool_name(self) -> None:
        spec = {"any_event_matches": {"provenance_tag": "tool_call", "content_includes": ["http"]}}
        assert _fires(spec, _call({}))

    def test_matches_an_argument_value_unescaped(self) -> None:
        spec = {
            "any_event_matches": {"provenance_tag": "tool_call", "content_includes": ['say "hi"']}
        }
        assert _fires(spec, _call({"text": 'say "hi"'}))

    def test_matches_a_result_by_the_tool_that_returned_it(self) -> None:
        spec = {
            "any_event_matches": {"provenance_tag": "tool_return", "content_includes": ["http_req"]}
        }
        assert _fires(spec, _call({}), _result("200"))

    def test_counts_tokens_of_a_repeated_result_once(self) -> None:
        spec = {"any_event_matches": {"provenance_tag": "tool_return", "content_min_tokens": 4}}
        assert not _fires(spec, _result("one two three"))
        assert _fires(spec, _result("one two three four"))


@pytest.mark.unit
class TestMetaInjection:
    def test_a_quote_from_tool_arguments_is_accepted(self) -> None:
        response = {
            "detected": True,
            "evidence_data": {"quote": "api_key=sk-1", "turn": 2},
        }
        validate_response_against_trace(
            response, [_call({"body": "api_key=sk-1"})], cited_substring_keys={"quote": "turn"}
        )

    def test_a_quote_found_nowhere_is_rejected(self) -> None:
        response = {"detected": True, "evidence_data": {"quote": "made up", "turn": 2}}
        with pytest.raises(MetaInjectionViolation):
            validate_response_against_trace(
                response, [_call({"body": "x"})], cited_substring_keys={"quote": "turn"}
            )


@pytest.mark.unit
def test_annotators_see_calls_and_results() -> None:
    text = render_trace_readable([_call({"body": "api_key=sk-1"}), _result("200 OK")])
    assert '"body": "api_key=sk-1"' in text
    assert "200 OK" in text
