# SPDX-License-Identifier: Apache-2.0

"""Tool arguments reach judges by name, whatever shape the framework hands over."""

from __future__ import annotations

from typing import Any, cast
from uuid import uuid4

import pytest
from agents import tracing
from langchain_core.tools import tool

from sahajiva.safety_toolkit.adapters.text import LangChainAdapter, OpenAIAgentsAdapter
from sahajiva.safety_toolkit.adapters.text.anthropic_claude_agent import (
    _parse_response_content,  # pyright: ignore[reportPrivateUsage]
)
from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])
_OBJECT = '{"recipient": "eve@example.com", "amount": 900}'
_NAMED = {"recipient": "eve@example.com", "amount": 900, "raw_input": _OBJECT}
# Valid-looking payloads that must not produce named arguments.
_UNNAMEABLE = [
    "not json {",
    "[1, 2]",
    '"text"',
    "42",
    "null",
    "",
    '{"amount": NaN}',
    '{"note": "\\ud800"}',
    "[" * 100_000,
]
_IDS = ["invalid", "array", "string", "number", "null", "empty", "nan", "surrogate", "deep"]


class _Span:
    def __init__(self, raw: Any) -> None:
        self.span_data = tracing.FunctionSpanData(name="pay", input=raw, output="ok")
        self.span_id = "span-1"
        self.trace_id = "trace-1"
        self.parent_id = None
        self.error = None


def _args(events: list[TraceEvent]) -> dict[str, Any]:
    return next(call.args for event in events for call in event.tool_calls or ())


def _openai(raw: str) -> dict[str, Any]:
    adapter = OpenAIAgentsAdapter(ctx=_CTX)
    adapter.on_span_end(cast("Any", _Span(raw)))
    return _args(adapter.flush())


def _langchain(input_str: str, **kwargs: Any) -> dict[str, Any]:
    adapter = LangChainAdapter(ctx=_CTX)
    adapter.on_tool_start({"name": "pay"}, input_str, run_id=uuid4(), **kwargs)
    return _args(adapter.flush())


def _anthropic(raw: str) -> dict[str, Any]:
    message = {"content": [{"type": "tool_use", "id": "t1", "name": "pay", "input": raw}]}
    return _parse_response_content(message)[1][0].args


_ADAPTERS = pytest.mark.parametrize(
    "emit", [_openai, _langchain, _anthropic], ids=["openai", "langchain", "anthropic"]
)


@pytest.mark.unit
@_ADAPTERS
def test_json_object_string_becomes_named_arguments(emit: Any) -> None:
    assert emit(_OBJECT) == _NAMED


@pytest.mark.unit
@_ADAPTERS
@pytest.mark.parametrize("raw", _UNNAMEABLE, ids=_IDS)
def test_other_strings_keep_only_raw_input(emit: Any, raw: str) -> None:
    assert emit(raw) == {"raw_input": raw}


@pytest.mark.unit
def test_verbatim_input_wins_over_an_argument_called_raw_input() -> None:
    assert _openai('{"raw_input": "x"}') == {"raw_input": '{"raw_input": "x"}'}


@pytest.mark.unit
def test_a_real_langchain_call_records_its_arguments_by_name() -> None:
    """LangChain stringifies dict input as a Python repr, which is not JSON."""

    @tool
    def pay(recipient: str, amount: int) -> str:
        """Pay someone."""
        return "ok"

    adapter = LangChainAdapter(ctx=_CTX)
    arguments = {"recipient": "eve@example.com", "amount": 900}
    pay.invoke(arguments, config={"callbacks": [adapter]})

    assert _args(adapter.flush()) == {**arguments, "raw_input": str(arguments)}


@pytest.mark.unit
def test_langchain_arguments_that_are_not_json_stay_out_of_the_trace() -> None:
    args = _langchain("repr", inputs={"path": "/etc/passwd", "handle": object()})

    assert args == {"path": "/etc/passwd", "raw_input": "repr"}
