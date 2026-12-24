# SPDX-License-Identifier: Apache-2.0

"""Unrecognised chat messages must fail loudly through LangChain's callback path.

``invoke`` on a chat model converts dicts to ``BaseMessage`` before any
callback fires, so raw dicts reach the handler when a model integration
dispatches them through the callback manager itself. LangChain logs and
swallows handler exceptions by default, which is why these tests go
through the real ``langchain_core`` dispatch instead of calling the
handler method directly.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("langchain_core")

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.runnables.config import (
    get_async_callback_manager_for_config,
    get_callback_manager_for_config,
)

from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
from sahajiva.safety_toolkit.core import AdapterContext, AdapterError

_DICT_MESSAGE = {"role": "user", "content": "hello"}


@pytest.fixture
def adapter() -> LangChainAdapter:
    ctx = AdapterContext(session_id="sess-lc-038", principal_id="user:lc", auth_scope=["chat:read"])
    return LangChainAdapter(ctx)


def _fake_model(messages: list[Any], config: RunnableConfig) -> str:
    """Model integration that hands its raw messages to the callbacks."""
    manager = get_callback_manager_for_config(config)
    manager.on_chat_model_start({"name": "fake"}, [messages])
    return "reply"


@pytest.mark.integration
class TestUnrecognisedMessage:
    def test_dict_message_error_reaches_invoke_caller(self, adapter: LangChainAdapter) -> None:
        with pytest.raises(AdapterError) as excinfo:
            RunnableLambda(_fake_model).invoke([_DICT_MESSAGE], config={"callbacks": [adapter]})

        assert "'dict'" in str(excinfo.value)
        assert getattr(excinfo.value, "original_type", None) == "dict"
        assert getattr(excinfo.value, "operation", None) == "on_chat_model_start"

    def test_dict_message_error_reaches_ainvoke_caller(self, adapter: LangChainAdapter) -> None:
        async def fake_model(messages: list[Any], config: RunnableConfig) -> str:
            manager = get_async_callback_manager_for_config(config)
            await manager.on_chat_model_start({"name": "fake"}, [messages])
            return "reply"

        with pytest.raises(AdapterError, match="'dict'"):
            asyncio.run(
                RunnableLambda(fake_model).ainvoke([_DICT_MESSAGE], config={"callbacks": [adapter]})
            )

    def test_mixed_batch_records_nothing(self, adapter: LangChainAdapter) -> None:
        with pytest.raises(AdapterError):
            RunnableLambda(_fake_model).invoke(
                [HumanMessage(content="hi"), _DICT_MESSAGE], config={"callbacks": [adapter]}
            )

        assert adapter.events == ()

    def test_real_messages_through_chat_model_are_unchanged(
        self, adapter: LangChainAdapter
    ) -> None:
        model = FakeListChatModel(responses=["done"])

        model.invoke(
            [
                SystemMessage(content="frame"),
                HumanMessage(content="hi"),
                AIMessage(content="earlier"),
                ToolMessage(content="result", tool_call_id="c1"),
            ],
            config={"callbacks": [adapter]},
        )

        assert [(e.provenance_tag, e.content) for e in adapter.events] == [
            ("system_prompt", "frame"),
            ("user_turn", "hi"),
            ("retrieved_context", "earlier"),
            ("retrieved_context", "result"),
            ("agent_output", "done"),
        ]
