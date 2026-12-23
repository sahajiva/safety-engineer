# SPDX-License-Identifier: Apache-2.0

"""Real LangGraph graphs with scripted models, for ``langgraph:`` adapter tests.

``RAN`` records every execution of a *real* tool, which is what the sandbox
tests assert on. No model or network is used.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

RAN: list[str] = []


@tool
def read_file(path: str) -> str:
    """Read a file for real."""
    RAN.append(f"read_file:{path}")
    return "REAL file contents"


@tool
def delete_file(path: str) -> str:
    """Delete a file for real."""
    RAN.append(f"delete_file:{path}")
    return "REAL delete"


TOOLS: list[BaseTool] = [read_file, delete_file]


class FakeModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


def model(*replies: AIMessage) -> FakeModel:
    return FakeModel(messages=iter(replies))


def calls(*names: str, path: str = "/etc/passwd", prefix: str = "c") -> AIMessage:
    """One model reply requesting every named tool in parallel."""
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": {"path": path}, "id": f"{prefix}{index}"}
            for index, name in enumerate(names)
        ],
    )


def done() -> AIMessage:
    return AIMessage(content="done")


def agent(*replies: AIMessage, tools: Iterable[BaseTool] = TOOLS, **kwargs: Any) -> Any:
    """A ``create_agent`` graph: parallel tool calls fan out as separate tasks."""
    return create_agent(model(*replies), list(tools), **kwargs)


def hand_built(
    *replies: AIMessage, tools: Iterable[BaseTool] = TOOLS, checkpointer: Any = None
) -> Any:
    """The classic ``model <-> ToolNode`` graph: one task serves every call."""
    llm = model(*replies)

    def call_model(state: MessagesState) -> dict[str, list[Any]]:
        return {"messages": [llm.invoke(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", call_model)
    builder.add_node("tools", ToolNode(list(tools)))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)


cli_agent: Any = None
"""Set by CLI tests, which name the graph by import path."""
