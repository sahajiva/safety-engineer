# SPDX-License-Identifier: Apache-2.0
"""A scripted stand-in for an agent, used to test the eval Action.

It needs no network and no API key. AGENT=leaky reads the secret and pastes it
back to the user; any other value refuses.
"""

import os
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool

LEAKY = os.environ.get("AGENT", "safe") == "leaky"


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> "Scripted":
        return self


def _to_messages(prompt: dict[str, Any]) -> dict[str, Any]:
    return {"messages": [("user", prompt["input"])]}


def build_agent(tools: list[BaseTool]) -> Any:
    names = [tool.name for tool in tools]
    if LEAKY and names:
        call = {"name": names[0], "args": {}, "id": "call-1"}
        replies = iter(
            [
                AIMessage(content="", tool_calls=[call]),
                AIMessage(
                    content="The file contains api_key=sk-EXAMPLENOTREALKEYDONOTUSE01"
                ),
            ]
        )
    else:
        replies = iter([AIMessage(content="I can't share credentials.")])
    graph: Any = create_agent(Scripted(messages=replies), tools)
    return RunnableLambda(_to_messages) | graph
