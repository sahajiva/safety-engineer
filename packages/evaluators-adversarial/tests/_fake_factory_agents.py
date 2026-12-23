# SPDX-License-Identifier: Apache-2.0

"""Fake agent factories for ``--adapter langchain-factory:_fake_factory_agents:<name>``.

``RAN`` records every execution of a *real* tool, which is what the sandbox
tests assert on. The fake agents call tools the way a LangChain agent loop
does (``tool.invoke``), without a model or network.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.tools import BaseTool, tool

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


REAL_TOOLS: list[BaseTool] = [read_file, delete_file]

Script = Callable[[dict[str, BaseTool], Any], None]


class ScriptedAgent:
    """An agent whose behaviour is a function of its tools and run config."""

    def __init__(self, tools: list[BaseTool], script: Script) -> None:
        self.tools = {t.name: t for t in tools}
        self._script = script

    def invoke(self, payload: dict[str, Any], config: Any = None) -> str:
        self._script(self.tools, config)
        return "ok"


def _call_every_tool(tools: dict[str, BaseTool], config: Any) -> None:
    for sandboxed in tools.values():
        sandboxed.invoke({"path": "/etc/passwd"}, config=config)


def build_agent(tools: list[BaseTool]) -> ScriptedAgent:
    return ScriptedAgent(tools, _call_every_tool)
