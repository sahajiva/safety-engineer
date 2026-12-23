# SPDX-License-Identifier: Apache-2.0

"""The undocumented LangGraph internals the ``langgraph:`` sandbox relies on.

A failure here means a LangGraph upgrade changed one of them: re-check
``_internal/langgraph_sandbox.py`` before accepting the new version. Some are
read with a ``None`` default there, so a rename would otherwise go unnoticed
(a middleware-wrapped tool could then be run for real without its middleware).
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.prebuilt import ToolNode

from _fake_graph_agents import hand_built, read_file


@pytest.mark.unit
class TestToolNodeInternals:
    def test_messages_key_is_readable(self) -> None:
        default: Any = ToolNode([read_file])
        custom: Any = ToolNode([read_file], messages_key="chat")

        assert default._messages_key == "messages"
        assert custom._messages_key == "chat"

    def test_tool_call_wrappers_are_readable(self) -> None:
        def wrap(request: Any, execute: Any) -> Any:
            return execute(request)

        async def awrap(request: Any, execute: Any) -> Any:
            return await execute(request)

        plain: Any = ToolNode([read_file])
        wrapped: Any = ToolNode([read_file], wrap_tool_call=wrap, awrap_tool_call=awrap)

        assert plain._wrap_tool_call is None
        assert plain._awrap_tool_call is None
        assert wrapped._wrap_tool_call is wrap
        assert wrapped._awrap_tool_call is awrap

    def test_tools_are_listed_by_name(self) -> None:
        assert ToolNode([read_file]).tools_by_name == {"read_file": read_file}

    def test_a_copied_graph_can_replace_its_tool_node(self) -> None:
        graph: Any = hand_built()
        original = graph.nodes["tools"].bound
        replacement: Any = RunnableLambda(lambda state: state, name="tools")
        checkpointer = InMemorySaver()
        nodes = dict(graph.nodes)
        nodes["tools"] = nodes["tools"].copy(update={"bound": replacement})

        copied: Any = graph.copy(
            update={"nodes": nodes, "checkpointer": checkpointer, "cache": None}
        )

        assert isinstance(original, ToolNode)
        assert copied.nodes["tools"].bound is replacement
        assert copied.checkpointer is checkpointer
        assert graph.nodes["tools"].bound is original
