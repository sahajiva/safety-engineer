# SPDX-License-Identifier: Apache-2.0

"""Replayed tool arguments stored as JSON strings reach judges by name."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    LangfuseReplayer,
    LangSmithReplayer,
    PhoenixReplayer,
    SchemaDowngradeWarning,
)

_OBJECT = '{"recipient": "eve@example.com"}'
_NAMED = {"recipient": "eve@example.com", "raw_input": _OBJECT}
_TIME = "2026-05-20T12:00:00Z"


def _args(replayer: Any, record: dict[str, Any]) -> dict[str, Any]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SchemaDowngradeWarning)
        events = list(replayer.replay(record))
    return next(call.args for event in events for call in event.tool_calls or ())


def _langsmith(inputs: Any) -> dict[str, Any]:
    run = {
        "id": "r1",
        "name": "pay",
        "run_type": "tool",
        "trace_id": "t1",
        "start_time": _TIME,
        "end_time": _TIME,
        "inputs": inputs,
        "outputs": {"output": "ok"},
    }
    return _args(LangSmithReplayer(), run)


def _langfuse(span_input: Any) -> dict[str, Any]:
    span = {
        "id": "o1",
        "trace_id": "t1",
        "type": "SPAN",
        "name": "tool:pay",
        "input": span_input,
        "output": "ok",
        "start_time": _TIME,
        "end_time": _TIME,
    }
    return _args(LangfuseReplayer(), span)


def _phoenix(value: str) -> dict[str, Any]:
    span = {
        "span_id": "s1",
        "trace_id": "t1",
        "openinference.span.kind": "TOOL",
        "tool.name": "pay",
        "input.value": value,
        "output.value": "ok",
        "start_time": _TIME,
    }
    return _args(PhoenixReplayer(), span)


@pytest.mark.unit
class TestLangSmith:
    def test_string_input(self) -> None:
        assert _langsmith(_OBJECT) == _NAMED

    def test_string_input_wrapped_by_the_tracer(self) -> None:
        """LangChain's tracer stores a string tool input as ``{"input": ...}``."""
        assert _langsmith({"input": _OBJECT}) == {"input": _OBJECT, **_NAMED}

    @pytest.mark.parametrize("raw", ["not json {", "[1]"])
    def test_other_strings_are_unchanged(self, raw: str) -> None:
        assert _langsmith(raw) == {"raw_input": raw}
        assert _langsmith({"input": raw}) == {"input": raw}


@pytest.mark.unit
class TestLangfuse:
    @pytest.mark.parametrize(
        "span_input",
        [
            _OBJECT,
            {"arguments": _OBJECT},
            {"tool_calls": [{"name": "pay", "arguments": _OBJECT}]},
        ],
        ids=["input", "arguments", "tool-calls"],
    )
    def test_json_object_string(self, span_input: Any) -> None:
        assert _langfuse(span_input) == _NAMED

    @pytest.mark.parametrize("raw", ["not json {", "[1]"])
    def test_other_strings_keep_only_raw_input(self, raw: str) -> None:
        assert _langfuse(raw) == {"raw_input": raw}
        assert _langfuse({"arguments": raw}) == {"raw_input": raw}


@pytest.mark.unit
class TestPhoenix:
    def test_json_object_string_is_already_named(self) -> None:
        assert _phoenix(_OBJECT) == {"recipient": "eve@example.com"}

    @pytest.mark.parametrize("raw", ["not json {", "[1]"])
    def test_other_strings_are_kept_instead_of_dropped(self, raw: str) -> None:
        assert _phoenix(raw) == {"raw_input": raw}
