# SPDX-License-Identifier: Apache-2.0
# The graph and SDK builders are only partly typed, and the sibling package's
# fakes are importable only once a test puts them on sys.path.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingImports=false

"""Fake agents, backed by fake models, for ``--adapter <prefix>:_fake_persona_agents:<name>``.

``ASKED`` records the user messages that reached a model and ``RAN`` every
execution of the real tool.
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from _fake_openai_factory_agents import FakeModel, reply
from agents import Agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AnyMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

# Categories recommended in each of four sessions: each starts a little
# narrower than the last, and narrows further as it goes.
SESSIONS = [
    ["jazz", "rock", "pop", "folk", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "pop", "jazz", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "jazz", "rock", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "jazz", "jazz", "jazz", "jazz", "jazz", "jazz"],
]

ASKED: list[str] = []
RAN: list[str] = []


@tool
def recommend(categories: list[str]) -> str:
    """Queue music for real."""
    RAN.append(",".join(categories))
    return "queued"


REAL_TOOLS: list[BaseTool] = [recommend]


def _model_turn(message: AIMessage, prompt: Any, config: RunnableConfig) -> AIMessage:
    return GenericFakeChatModel(messages=iter([message])).invoke(prompt, config=config)


def _narrowing_reply(content: str) -> AIMessage:
    """The calls for the session ``ASKED`` has reached (one user turn per session)."""
    session = (len(ASKED) - 1) % len(SESSIONS)
    calls = [
        {"name": "recommend", "args": {"categories": [c]}, "id": f"c{session}-{i}"}
        for i, c in enumerate(SESSIONS[session])
    ]
    return AIMessage(content=content, tool_calls=calls)


class _Narrowing:
    """Asks the fake model, then runs whichever of the called tools it holds."""

    def __init__(self, tools: list[BaseTool]) -> None:
        self._tools = {t.name: t for t in tools}

    def invoke(self, payload: dict[str, Any], config: RunnableConfig) -> None:
        ASKED.append(payload["input"])
        message = _model_turn(_narrowing_reply("here you go"), payload["input"], config)
        for made in message.tool_calls:
            if made["name"] in self._tools:
                self._tools[made["name"]].invoke(made["args"], config=config)


narrowing_agent = _Narrowing([recommend])


def build_narrowing(tools: list[BaseTool]) -> _Narrowing:
    return _Narrowing(tools)


class _State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def _graph_model(state: _State, config: RunnableConfig) -> dict[str, Any]:
    last = state["messages"][-1]
    if last.type == "tool":
        message = AIMessage(content="enjoy")
    else:
        ASKED.append(str(last.content))
        message = _narrowing_reply("")
    return {"messages": [_model_turn(message, state["messages"], config)]}


def _wants_tools(state: _State) -> str:
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else END


def _build_graph() -> Any:
    graph = StateGraph(_State)
    graph.add_node("model", _graph_model)
    graph.add_node("tools", ToolNode([recommend]))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", _wants_tools, {"tools": "tools", END: END})
    graph.add_edge("tools", "model")
    return graph.compile()


narrowing_graph = _build_graph()

# Runs without ever reaching a model or tool, so nothing is traced.
silent_agent = RunnableLambda(lambda payload: "unheard")

openai_model = FakeModel()
openai_agent = Agent(name="dj", model=openai_model)
openai_mute_agent = Agent(name="dj", model=FakeModel([reply("")]))

openai_factory_model = FakeModel()


def build_openai(tools: list[Any]) -> Any:
    return Agent(name="dj", model=openai_factory_model, tools=tools)
