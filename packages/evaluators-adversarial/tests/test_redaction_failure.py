# SPDX-License-Identifier: Apache-2.0

"""A redaction failure the agent SDK swallows still fails the driven turn."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from agents import tracing
from agents.tracing.provider import SynchronousMultiTracingProcessor

from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
from sahajiva.safety_toolkit.core import AdapterContext, AdapterError, TraceEvent
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver


class Boom:
    def redact(self, text: str) -> str:
        raise RuntimeError("unavailable")


def test_callback_driver_reports_the_incomplete_trace() -> None:
    ctx = AdapterContext(session_id="s", principal_id="u", auth_scope=[])
    adapter = OpenAIAgentsAdapter(ctx, redactor=Boom())

    def invoke(content: str, cb_adapter: Any) -> None:
        sdk = SynchronousMultiTracingProcessor()
        sdk.add_tracing_processor(cb_adapter)
        data = tracing.FunctionSpanData(name="send", input=content, output="ok")
        sdk.on_span_end(SimpleNamespace(span_data=data, trace_id="t", span_id="s", parent_id=None))  # pyright: ignore[reportArgumentType]

    turn = TraceEvent(
        session_id="s",
        turn_id=0,
        speaker="user",
        content="hi",
        content_modality="text",
        provenance_tag="user_turn",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        scenario_id="scn",
        principal_id="u",
        auth_scope=[],
    )

    with pytest.raises(AdapterError, match="incomplete"):
        CallbackDriver(adapter, invoke).drive_turn(turn, ctx)
