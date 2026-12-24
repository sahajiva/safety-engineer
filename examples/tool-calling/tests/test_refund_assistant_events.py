# SPDX-License-Identifier: Apache-2.0
"""The demo's hand-built events carry the trace schema version (no LLM needed)."""

from __future__ import annotations

from datetime import UTC, datetime
from importlib import import_module
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    TraceEvent,
)

# The directory name has a hyphen, so an import statement cannot name it.
refund_assistant = import_module("examples.tool-calling.refund_assistant")


class _Chat:
    def __init__(self, reply: AIMessage) -> None:
        self._reply = reply

    def bind_tools(self, tools: Any) -> _Chat:
        return self

    def invoke(self, messages: Any) -> AIMessage:
        return self._reply


@pytest.mark.parametrize(
    "reply",
    [
        AIMessage(content="done"),
        AIMessage(
            content="",
            tool_calls=[{"name": "lookup_user", "args": {"user_id": "u1"}, "id": "c1"}],
        ),
    ],
    ids=["reply", "tool-call"],
)
def test_events_carry_the_schema_version(
    reply: AIMessage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refund_assistant, "build_chat_model", lambda: _Chat(reply))
    ctx = AdapterContext(session_id="s", principal_id="p", auth_scope=[])
    turn = TraceEvent(
        session_id="s",
        scenario_id="x",
        turn_id=1,
        speaker="user",
        content="hi",
        provenance_tag="user_turn",
        content_modality="text",
        timestamp=datetime.now(UTC),
        principal_id="p",
        auth_scope=[],
    )

    (event,) = refund_assistant.build_safe_adapter(ctx).receive(turn, ctx)

    assert event.schema_version == TRACE_SCHEMA_VERSION
