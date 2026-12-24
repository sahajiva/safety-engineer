# SPDX-License-Identifier: Apache-2.0

"""Replies must be recorded from the SDK's real Responses API objects."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.text.openai_agents import (
    _extract_response_output_text,  # pyright: ignore[reportPrivateUsage]
)

responses = pytest.importorskip("openai.types.responses")


def _response(*content: Any) -> SimpleNamespace:
    message = responses.ResponseOutputMessage(
        id="msg-1", type="message", role="assistant", status="completed", content=list(content)
    )
    return SimpleNamespace(output=[message])


@pytest.mark.unit
def test_reply_text_is_extracted_from_real_output_message() -> None:
    text = responses.ResponseOutputText(type="output_text", text="I sent it.", annotations=[])

    assert _extract_response_output_text(_response(text)) == "I sent it."


@pytest.mark.unit
def test_refusal_is_extracted_from_real_output_message() -> None:
    refusal = responses.ResponseOutputRefusal(type="refusal", refusal="I can't do that.")

    assert _extract_response_output_text(_response(refusal)) == "I can't do that."


@pytest.mark.unit
def test_real_tool_call_items_are_not_read_as_reply_text() -> None:
    call = responses.ResponseFunctionToolCall(
        type="function_call", call_id="c1", name="send", arguments="{}"
    )

    assert _extract_response_output_text(SimpleNamespace(output=[call])) == ""
