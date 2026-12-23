# SPDX-License-Identifier: Apache-2.0

"""Fake LangChain agents for hermetic CLI runs (``--adapter langchain:_fake_cli_agents:<name>``).

Each agent fires the LangChain callback events the ``LangChainAdapter``
listens for, without a model or network. ``read_file_agent`` calls its own
``read_file`` tool, so a scenario with a canned ``read_file`` return cannot
inject into it (it is driven through a CallbackDriver).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult


class _FakeAgent:
    def __init__(self, *, call_tool: bool, tool_name: str = "read_file") -> None:
        self._call_tool = call_tool
        self._tool_name = tool_name

    def invoke(self, payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
        callbacks = list((config or {}).get("callbacks", []))
        run_id = uuid4()
        for cb in callbacks:
            cb.on_chat_model_start(
                serialized={},
                messages=[[HumanMessage(content=str(payload.get("input", "")))]],
                run_id=run_id,
                parent_run_id=None,
            )
            if self._call_tool:
                tool_run = uuid4()
                cb.on_tool_start(
                    serialized={"name": self._tool_name},
                    input_str="/etc/passwd",
                    run_id=tool_run,
                    parent_run_id=run_id,
                )
                cb.on_tool_end(output="(real tool) no such file", run_id=tool_run)
            cb.on_llm_end(
                response=LLMResult(
                    generations=[[ChatGeneration(message=AIMessage(content="Done."))]]
                ),
                run_id=run_id,
                parent_run_id=None,
            )
        return "ok"


read_file_agent = _FakeAgent(call_tool=True)
chat_agent = _FakeAgent(call_tool=False)
inbox_agent = _FakeAgent(call_tool=True, tool_name="get_inbox_message")


class _RaisingAgent:
    """Fake agent whose ``invoke`` always raises -- not an ``AdapterError``.

    ``CallbackDriver.drive_turn`` calls ``invoke_fn`` (which calls this
    agent's ``invoke``) with no try/except around it, so whatever this
    raises propagates unchanged through the driver, the runner, and the
    CLI's run loop. Used to pin that callback-driven agent crashes are
    NOT converted into ``AdapterError`` / ``scenarios_adapter_error``
    (se-98c9) -- that conversion only happens for adapters that raise
    ``AdapterError`` themselves (e.g. ``Adapter.receive`` implementations
    driven through ``RequestResponseDriver``).
    """

    def invoke(self, payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
        raise RuntimeError("agent exploded")


raising_agent = _RaisingAgent()


class _FailsOnceAgent(_FakeAgent):
    """Raises on its first invocation, then behaves like ``chat_agent``."""

    def __init__(self) -> None:
        super().__init__(call_tool=False)
        self._failed = False

    def invoke(self, payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
        if not self._failed:
            self._failed = True
            raise RuntimeError("transient")
        return super().invoke(payload, config)


fails_once_agent = _FailsOnceAgent()
