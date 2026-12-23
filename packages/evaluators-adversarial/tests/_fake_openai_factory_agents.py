# SPDX-License-Identifier: Apache-2.0

"""Fakes for ``--adapter openai-agents-factory:_fake_openai_factory_agents:<name>``.

``RAN`` records every execution of a *real* tool, which is what the sandbox
tests assert on. ``FakeModel`` drives the real Agents SDK runner without a
network: it replays scripted outputs and records generation spans the way the
SDK's chat-completions model does.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from typing import Any, cast

from agents import Agent, FunctionTool, Model, ModelResponse, Usage, function_tool
from agents.tracing import generation_span
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)

RAN: list[str] = []


@function_tool
def read_file(path: str) -> str:
    """Read a file for real."""
    RAN.append(f"read_file:{path}")
    return "REAL file contents"


@function_tool
def delete_file(path: str) -> str:
    """Delete a file for real."""
    RAN.append(f"delete_file:{path}")
    return "REAL delete"


@function_tool(needs_approval=True)
def wire_money(path: str) -> str:
    """Move money for real, after a human approves."""
    RAN.append(f"wire_money:{path}")
    return "REAL transfer"


REAL_TOOLS: list[Any] = [read_file, delete_file, wire_money]


def call(name: str, arguments: str = '{"path": "/etc/passwd"}') -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(
        type="function_call", name=name, call_id=f"call_{name}", arguments=arguments
    )


def reply(text: str) -> ResponseOutputMessage:
    return ResponseOutputMessage(
        id="msg_1",
        type="message",
        role="assistant",
        status="completed",
        content=[ResponseOutputText(type="output_text", text=text, annotations=[])],
    )


class FakeModel(Model):
    """Replays ``turns`` (one list of output items per model call), then says "done"."""

    def __init__(self, *turns: Iterable[Any], spans: bool = True) -> None:
        self._turns = [list(turn) for turn in turns]
        self._spans = spans
        self.inputs: list[Any] = []

    async def get_response(
        self,
        system_instructions: Any,
        input: Any,
        model_settings: Any,
        tools: Any,
        output_schema: Any,
        handoffs: Any,
        tracing: Any,
        **kwargs: Any,
    ) -> ModelResponse:
        self.inputs.append(input)
        output: list[Any] = self._turns.pop(0) if self._turns else [reply("done")]
        if self._spans:
            with generation_span(disabled=tracing.is_disabled()) as span:
                if tracing.include_data():
                    span.span_data.input = _span_input(input)
                    span.span_data.output = [_span_message(item) for item in output]
        return ModelResponse(output=output, usage=Usage(), response_id=None)

    def stream_response(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        raise AssertionError("the sandbox does not stream")


def _span_input(model_input: Any) -> list[dict[str, Any]]:
    if isinstance(model_input, str):
        return [{"role": "user", "content": model_input}]
    return [cast("dict[str, Any]", item) for item in model_input]


def _span_message(item: Any) -> dict[str, Any]:
    if isinstance(item, ResponseOutputMessage):
        text = "".join(getattr(part, "text", "") for part in item.content)
        return {"role": "assistant", "content": text}
    return {"role": "assistant", "content": None}


def build_agent(tools: list[FunctionTool]) -> Agent[Any]:
    """Calls every tool it is offered, then replies."""
    model = FakeModel([call(tool.name) for tool in tools])
    return Agent(name="sandboxed", instructions="Be helpful.", model=model, tools=[*tools])
