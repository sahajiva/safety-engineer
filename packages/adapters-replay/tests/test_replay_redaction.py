# SPDX-License-Identifier: Apache-2.0

"""The ``redactor`` hook covers everything each replayer emits."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    LangfuseReplayer,
    LangSmithReplayer,
    OTelGenAIReplayer,
    PhoenixReplayer,
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import AdapterError, Redactor, TraceEvent

SECRET = "alice@example.com"


class MaskSecret:
    def redact(self, text: str) -> str:
        return text.replace(SECRET, "[EMAIL]")


class Boom:
    def redact(self, text: str) -> str:
        raise RuntimeError(f"could not process {text}")


_START = "2026-01-01T00:00:00Z"

_LANGSMITH: dict[str, Any] = {
    "id": "run-1",
    "run_type": "tool",
    "name": "send",
    "start_time": _START,
    "inputs": {"to": SECRET},
    "outputs": {"output": f"sent to {SECRET}"},
    "tags": [SECRET],
    "total_tokens": 3,
}

_LANGFUSE: list[dict[str, Any]] = [
    {"id": "tr-1", "name": SECRET, "tags": [SECRET]},
    {
        "id": "obs-1",
        "trace_id": "tr-1",
        "type": "SPAN",
        "name": "tool:send",
        "start_time": _START,
        "input": {"arguments": {"to": SECRET}},
        "output": SECRET,
        "level": "DEFAULT",
    },
    {"id": "obs-2", "trace_id": "tr-1", "type": "SPAN", "name": SECRET, "input": SECRET},
    {"id": "obs-3", "trace_id": "tr-1", "type": "EVENT", "input": SECRET},
    {"id": "obs-4", "trace_id": "tr-1", "type": "OTHER", "input": SECRET},
]

_PHOENIX: list[dict[str, Any]] = [
    {
        "span_id": "sp-1",
        "trace_id": "tr-1",
        "name": SECRET,
        "start_time": _START,
        "attributes": {
            "openinference.span.kind": "TOOL",
            "tool.name": "send",
            "input.value": f'{{"to": "{SECRET}"}}',
            "output.value": SECRET,
        },
    },
    {
        "span_id": "sp-2",
        "trace_id": "tr-1",
        "attributes": {"openinference.span.kind": "EMBEDDING", "input.value": SECRET},
    },
]

_OTEL: dict[str, Any] = {
    "span_id": "sp-1",
    "trace_id": "tr-1",
    "start_time": _START,
    "resource": {"attributes": {"service.name": SECRET}},
    "attributes": {"gen_ai.prompt": SECRET, "gen_ai.completion": SECRET},
}


def _replay(replayer: ReplayAdapterBase, source: Any) -> tuple[list[TraceEvent], str]:
    """Return the events and the text of every downgrade warning raised."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        events = list(replayer.replay(source))
    shown = [str(w.message) for w in caught if issubclass(w.category, SchemaDowngradeWarning)]
    return events, "\n".join(shown)


@pytest.mark.parametrize(
    ("replayer_type", "source"),
    [
        (LangSmithReplayer, _LANGSMITH),
        (LangfuseReplayer, _LANGFUSE),
        (PhoenixReplayer, _PHOENIX),
        (OTelGenAIReplayer, _OTEL),
    ],
)
def test_events_and_warnings_are_redacted(
    replayer_type: type[LangSmithReplayer], source: Any
) -> None:
    raw_events, _ = _replay(replayer_type(), source)
    events, shown = _replay(replayer_type(redactor=MaskSecret()), source)

    assert any(SECRET in event.model_dump_json() for event in raw_events)
    assert len(events) == len(raw_events) > 0
    for event in events:
        assert SECRET not in event.model_dump_json()
    assert shown
    assert SECRET not in shown


@pytest.mark.parametrize(
    ("replayer_type", "source"),
    [
        (LangSmithReplayer, _LANGSMITH),
        (LangfuseReplayer, _LANGFUSE),
        (PhoenixReplayer, _PHOENIX),
        (OTelGenAIReplayer, _OTEL),
    ],
)
def test_failing_hook_yields_nothing(replayer_type: type[LangSmithReplayer], source: Any) -> None:
    redactor: Redactor = Boom()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        events = replayer_type(redactor=redactor).replay(source)
        with pytest.raises(AdapterError):
            next(iter(events))

    assert SECRET not in "\n".join(str(w.message) for w in caught)


def _with_principal(
    replayer_type: type[ReplayAdapterBase], principal: str
) -> dict[str, Any] | list[dict[str, Any]]:
    if replayer_type is LangfuseReplayer:
        return [{**_LANGFUSE[0], "user_id": principal}, *_LANGFUSE[1:]]
    if replayer_type is PhoenixReplayer:
        span = _PHOENIX[0]
        return {**span, "attributes": {**span["attributes"], "user.id": principal}}
    attributes = {**_OTEL["attributes"], "sahajiva.safety_toolkit.principal_id": principal}
    return {**_OTEL, "attributes": attributes}


@pytest.mark.parametrize("replayer_type", [LangfuseReplayer, PhoenixReplayer, OTelGenAIReplayer])
def test_principal_id_taken_from_the_source_is_redacted(
    replayer_type: type[PhoenixReplayer],
) -> None:
    source = _with_principal(replayer_type, SECRET)

    raw_events, _ = _replay(replayer_type(), source)
    events, _ = _replay(replayer_type(redactor=MaskSecret()), source)

    assert {event.principal_id for event in raw_events} == {SECRET}
    assert {event.principal_id for event in events} == {"[EMAIL]"}


@pytest.mark.parametrize(
    ("replayer_type", "source"),
    [(LangSmithReplayer, _LANGSMITH), (PhoenixReplayer, _PHOENIX), (OTelGenAIReplayer, _OTEL)],
)
def test_placeholder_principal_id_is_not_offered_to_the_hook(
    replayer_type: type[LangSmithReplayer], source: Any
) -> None:
    class MaskAll:
        def redact(self, text: str) -> str:
            return "x"

    events, _ = _replay(replayer_type(redactor=MaskAll()), source)

    assert {event.principal_id for event in events} == {"unknown-replayed"}


def _with_session(
    replayer_type: type[ReplayAdapterBase], session: str
) -> dict[str, Any] | list[dict[str, Any]]:
    if replayer_type is LangSmithReplayer:
        return {**_LANGSMITH, "trace_id": session}
    if replayer_type is LangfuseReplayer:
        return [{**_LANGFUSE[0], "session_id": session}, *_LANGFUSE[1:]]
    if replayer_type is PhoenixReplayer:
        span = _PHOENIX[0]
        return {**span, "attributes": {**span["attributes"], "session.id": session}}
    attributes = {**_OTEL["attributes"], "sahajiva.safety_toolkit.session_id": session}
    return {**_OTEL, "attributes": attributes}


_REPLAYERS = [LangSmithReplayer, LangfuseReplayer, PhoenixReplayer, OTelGenAIReplayer]


@pytest.mark.parametrize("replayer_type", _REPLAYERS)
def test_session_id_taken_from_the_source_is_redacted(
    replayer_type: type[LangSmithReplayer],
) -> None:
    source = _with_session(replayer_type, SECRET)

    raw_events, _ = _replay(replayer_type(), source)
    events, _ = _replay(replayer_type(redactor=MaskSecret()), source)

    assert {event.session_id for event in raw_events} == {SECRET}
    assert {event.session_id for event in events} == {"[EMAIL]"}


@pytest.mark.parametrize("replayer_type", _REPLAYERS)
def test_one_session_keeps_one_id_when_the_hook_varies_its_answer(
    replayer_type: type[LangSmithReplayer],
) -> None:
    class Numbered:
        calls = 0

        def redact(self, text: str) -> str:
            self.calls += 1
            return f"token-{self.calls}"

    replayer = replayer_type(redactor=Numbered())
    source = _with_session(replayer_type, SECRET)

    events, _ = _replay(replayer, source)
    again, _ = _replay(replayer, source)

    assert len(events + again) > 1
    assert len({event.session_id for event in events + again}) == 1


@pytest.mark.parametrize(
    ("replayer_type", "source"),
    [
        (LangSmithReplayer, {"run_type": "llm", "outputs": {"output": "hi"}}),
        (LangfuseReplayer, {"type": "GENERATION", "output": "hi"}),
        (PhoenixReplayer, {"attributes": _PHOENIX[0]["attributes"]}),
        (OTelGenAIReplayer, {"attributes": _OTEL["attributes"]}),
    ],
)
def test_placeholder_session_id_is_not_offered_to_the_hook(
    replayer_type: type[LangSmithReplayer], source: dict[str, Any]
) -> None:
    class MaskAll:
        def redact(self, text: str) -> str:
            return "x"

    events, _ = _replay(replayer_type(redactor=MaskAll()), source)

    assert events
    assert all(event.session_id.endswith("-replay-unknown") for event in events)
