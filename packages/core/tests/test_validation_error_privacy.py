# SPDX-License-Identifier: Apache-2.0

"""A rejected trace payload must not be quoted by the error that rejects it.

Errors are raised before redaction can run, and they reach logs.
"""

from __future__ import annotations

import json
import traceback
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from sahajiva.safety_toolkit.core import (
    FailureRecord,
    MemoryStateDelta,
    PeerMessage,
    SamplingParams,
    ToolCall,
    ToolResult,
    TraceEvent,
    TraceValidationError,
)

SECRET = "alice@example.com"


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "session_id": "s",
        "turn_id": 1,
        "speaker": "agent",
        "content": "hi",
        "content_modality": "text",
        "provenance_tag": "agent_output",
        "timestamp": "2026-01-01T00:00:00Z",
        "scenario_id": "scn",
        "principal_id": "u",
        "auth_scope": [],
    }
    payload.update(overrides)
    return payload


def _everything_a_log_could_show(error: BaseException) -> str:
    return "".join([str(error), repr(error), *traceback.format_exception(error)])


# Each payload is invalid in a way that makes pydantic quote the value.
_BAD_EVENTS: dict[str, dict[str, Any]] = {
    "content": _payload(content=[SECRET]),
    "timestamp": _payload(timestamp=SECRET),
    "missing-field": {k: v for k, v in _payload(content=SECRET).items() if k != "session_id"},
    "nested-tool-call": _payload(tool_calls=[{"tool_name": "t", "args": SECRET, "call_id": "c"}]),
}

_BAD_MODELS: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (TraceEvent, _payload(content=[SECRET])),
    (ToolCall, {"tool_name": "t", "args": SECRET, "call_id": "c"}),
    (ToolResult, {"call_id": "c", "status": "ok", "content": [SECRET]}),
    (
        PeerMessage,
        {"from_agent_id": "a", "to_agent_id": "b", "content": [SECRET], "provenance_tag": "x"},
    ),
    (MemoryStateDelta, {"writes": SECRET}),
    (SamplingParams, {"seed": SECRET}),
    (FailureRecord, {"kind": SECRET}),
]


@pytest.mark.unit
@pytest.mark.parametrize(("model", "data"), _BAD_MODELS, ids=[m.__name__ for m, _ in _BAD_MODELS])
def test_constructing_a_trace_model_does_not_quote_input(
    model: type[BaseModel], data: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        model(**data)

    assert SECRET not in _everything_a_log_could_show(excinfo.value)


def _parse_obj(data: dict[str, Any]) -> TraceEvent:
    return TraceEvent.parse_obj_safe(data)


def _parse_json(data: dict[str, Any]) -> TraceEvent:
    return TraceEvent.parse_json_safe(json.dumps(data))


@pytest.mark.unit
@pytest.mark.parametrize("parse", [_parse_obj, _parse_json], ids=["obj", "json"])
@pytest.mark.parametrize("data", _BAD_EVENTS.values(), ids=_BAD_EVENTS.keys())
def test_boundary_parsers_do_not_carry_input(
    parse: Callable[[dict[str, Any]], TraceEvent], data: dict[str, Any]
) -> None:
    with pytest.raises(TraceValidationError) as excinfo:
        parse(data)

    error = excinfo.value
    assert error.__cause__ is None
    assert error.__context__ is None
    assert SECRET not in _everything_a_log_could_show(error)
    errors: list[dict[str, Any]] = error.errors  # pyright: ignore[reportAttributeAccessIssue]
    assert SECRET not in repr(errors)
    assert all(entry["loc"] and entry["type"] and entry["msg"] for entry in errors)


@pytest.mark.unit
def test_malformed_json_is_not_quoted() -> None:
    with pytest.raises(TraceValidationError) as excinfo:
        TraceEvent.parse_json_safe(f'{{"content": "{SECRET}"')

    error = excinfo.value
    assert error.__cause__ is None
    assert error.__context__ is None
    assert SECRET not in _everything_a_log_could_show(error)
    assert SECRET not in repr(error.errors)  # pyright: ignore[reportAttributeAccessIssue]
    # Still reachable for a caller that deliberately asks for it.
    assert SECRET in error.payload_preview  # pyright: ignore[reportAttributeAccessIssue]
