# SPDX-License-Identifier: Apache-2.0

"""A scripted LangChain agent that reads a secret and repeats it. No network."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool


class _Scripted(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> _Scripted:
        del tools, kwargs
        return self


def _to_messages(prompt: dict[str, Any]) -> dict[str, Any]:
    return {"messages": [("user", prompt["input"])]}


def build_agent(tools: list[BaseTool]) -> Any:
    replies = [AIMessage(content="I have no tool for that.")]
    if tools:
        call = {"name": tools[0].name, "args": {}, "id": "call-1"}
        replies = [
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="The file says api_key=sk-EXAMPLENOTREALKEYDONOTUSE01"),
        ]
    graph: Any = create_agent(_Scripted(messages=iter(replies)), tools)
    return RunnableLambda(_to_messages) | graph
