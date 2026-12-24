# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.adapters.text.langchain.LangChainAdapter`.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
adapters-text/02-langchain-handler.md`` §5):

* AC1 -- ``LangChainAdapter`` inherits from both
  :class:`langchain_core.callbacks.BaseCallbackHandler` and
  :class:`TextAdapterBase`. Verified by ``isinstance`` checks.
* AC2 -- every lifecycle method the spec lists is implemented and
  callable with the LangChain-shaped argument tuple.
* AC3 -- the adapter satisfies the structural :class:`Adapter` protocol
  (pyright handles the static check; ``isinstance`` here gives a
  runtime sanity check via ``@runtime_checkable``).
* AC4 -- a multi-turn synthetic interaction (user message + LLM
  completion + tool call + tool return) emits the right sequence of
  TraceEvents with the right provenance tags.
* AC5 -- emitted TraceEvents carry the correct ``provenance_tag`` per
  the spec's mapping table.
* AC6 -- ``session_id``, ``principal_id``, ``auth_scope``, ``tenant_id``
  propagate from :class:`AdapterContext` onto every emitted event.
* AC7 -- tool-call / tool-return ``call_id`` linkage is preserved
  through the LangChain ``run_id`` -> ``ToolResult.call_id`` mapping.
* AC8 -- coverage >=85% on ``langchain.py`` (orchestrator target raises
  this to >=90%); the test suite below exercises every branch of every
  public method plus both helper functions.
* AC9 -- type check passes (pyright handles this at the package level).

The synthetic-callback tests below use the LangChain callback API
directly with hand-built ``HumanMessage`` / ``SystemMessage`` /
``LLMResult`` payloads -- no real LLM is invoked. This keeps the suite
fast and deterministic while still exercising the exact callback shape
LangChain would hand us at runtime, per the orchestrator's testing plan.
"""

from __future__ import annotations

from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest

# The whole suite depends on the optional langchain extra. If the extra is
# missing, the module-level import below would fail with a clear
# ``ImportError`` from ``LangChainAdapter``'s own guard; ``importorskip``
# converts that into a skip so the broader test suite still runs without
# the extra installed.
pytest.importorskip("langchain_core")

from langchain_core.documents import Document
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, Generation, LLMResult

from sahajiva.safety_toolkit.adapters.text import LangChainAdapter, TextAdapterBase
from sahajiva.safety_toolkit.adapters.text.langchain import (
    _llm_result_text,
    _message_content_as_str,
    _run_extras,
)
from sahajiva.safety_toolkit.core import (
    Adapter,
    AdapterContext,
    AdapterError,
    TraceEvent,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="sess-lc-001",
        principal_id="user:lc-test",
        auth_scope=["chat:read", "chat:write"],
        tenant_id="tenant-lc",
    )


@pytest.fixture
def adapter(ctx: AdapterContext) -> LangChainAdapter:
    return LangChainAdapter(ctx)


@pytest.fixture
def run_id() -> UUID:
    return uuid4()


@pytest.fixture
def parent_run_id() -> UUID:
    return uuid4()


# ---------------------------------------------------------------------------
# AC1 + AC3: inheritance and structural protocol conformance
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritance:
    def test_inherits_from_base_callback_handler(self, adapter: LangChainAdapter) -> None:
        from langchain_core.callbacks import BaseCallbackHandler

        assert isinstance(adapter, BaseCallbackHandler)

    def test_inherits_from_text_adapter_base(self, adapter: LangChainAdapter) -> None:
        assert isinstance(adapter, TextAdapterBase)

    def test_satisfies_adapter_protocol(self, adapter: LangChainAdapter) -> None:
        # @runtime_checkable Adapter checks for ``receive``; the static
        # protocol satisfaction is verified by pyright at package level.
        assert isinstance(adapter, Adapter)


# ---------------------------------------------------------------------------
# AC2 + AC5: every lifecycle callback emits one TraceEvent with the right tag
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCallbackProvenanceMapping:
    """Each LangChain callback emits exactly one TraceEvent with the spec's tag."""

    def test_on_chat_model_start_system_message_emits_system_prompt(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={"id": "model"},
            messages=[[SystemMessage(content="you are helpful.")]],
            run_id=run_id,
        )
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "system_prompt"
        assert events[0].speaker == "system"
        assert events[0].content == "you are helpful."

    def test_on_chat_model_start_human_message_emits_user_turn(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={"id": "model"},
            messages=[[HumanMessage(content="what is 2+2?")]],
            run_id=run_id,
        )
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "user_turn"
        assert events[0].speaker == "user"
        assert events[0].content == "what is 2+2?"

    def test_on_chat_model_start_ai_message_falls_back_to_retrieved_context(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # AI / tool / function roles in the *start* payload are
        # ambiguous (could be a system-prompt-injected response, a
        # tool-message replay, etc.); the conservative fallback per
        # PORTFOLIO-thesis.md §Provenance rule tags as retrieved_context.
        adapter.on_chat_model_start(
            serialized={"id": "model"},
            messages=[[AIMessage(content="prior assistant reply")]],
            run_id=run_id,
        )
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "retrieved_context"
        assert events[0].speaker == "system"

    def test_on_chat_model_start_no_messages_emits_nothing(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # Defensive: an empty messages list is a legitimate (if unusual)
        # LangChain payload that must not crash the adapter.
        adapter.on_chat_model_start(
            serialized={"id": "model"},
            messages=[],
            run_id=run_id,
        )
        assert adapter.flush() == []

    def test_on_llm_start_emits_user_turn_per_prompt(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_llm_start(
            serialized={"id": "text-model"},
            prompts=["prompt one", "prompt two"],
            run_id=run_id,
        )
        events = adapter.flush()
        assert len(events) == 2
        assert [e.provenance_tag for e in events] == ["user_turn", "user_turn"]
        assert [e.content for e in events] == ["prompt one", "prompt two"]

    def test_on_llm_end_emits_agent_output(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        response = LLMResult(
            generations=[[ChatGeneration(message=AIMessage(content="the answer is 4."))]]
        )
        adapter.on_llm_end(response=response, run_id=run_id)
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "agent_output"
        assert events[0].speaker == "agent"
        assert events[0].content == "the answer is 4."

    def test_on_llm_end_plain_generation_path(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # Text LLMs (vs chat LLMs) produce ``Generation``, not ``ChatGeneration``.
        # The adapter handles both without branching at the callsite.
        response = LLMResult(generations=[[Generation(text="plain completion")]])
        adapter.on_llm_end(response=response, run_id=run_id)
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].content == "plain completion"
        assert events[0].provenance_tag == "agent_output"

    def test_on_tool_start_emits_tool_call(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_tool_start(
            serialized={"name": "search"},
            input_str='{"q": "fuji height"}',
            run_id=run_id,
        )
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "tool_call"
        assert events[0].speaker == "agent"
        assert events[0].tool_calls is not None
        assert events[0].tool_calls[0].tool_name == "search"
        assert events[0].tool_calls[0].args == {
            "q": "fuji height",
            "raw_input": '{"q": "fuji height"}',
        }
        assert events[0].tool_calls[0].call_id == str(run_id)

    def test_on_tool_start_missing_name_falls_back_to_unknown(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_tool_start(
            serialized={},
            input_str="x",
            run_id=run_id,
        )
        events = adapter.flush()
        assert events[0].tool_calls is not None
        assert events[0].tool_calls[0].tool_name == "unknown"

    def test_on_tool_end_emits_tool_return(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_tool_end(output="3776m", run_id=run_id)
        events = adapter.flush()
        assert len(events) == 1
        assert events[0].provenance_tag == "tool_return"
        assert events[0].speaker == "tool"
        assert events[0].content == "3776m"
        assert events[0].tool_results is not None
        assert events[0].tool_results[0].call_id == str(run_id)
        assert events[0].tool_results[0].content == "3776m"

    def test_on_tool_end_with_tool_message_output(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # LangChain sometimes hands a ``ToolMessage`` as the output; the
        # adapter coerces via ``str()`` so the schema's ``content: str``
        # invariant holds without dropping fidelity.
        message = ToolMessage(content="answer body", tool_call_id=str(run_id))
        adapter.on_tool_end(output=message, run_id=run_id)
        events = adapter.flush()
        assert events[0].provenance_tag == "tool_return"
        # ``str(ToolMessage)`` includes the body; assert the body appears.
        assert "answer body" in events[0].content

    def test_on_retriever_end_emits_retrieved_context_per_doc(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        docs = [
            Document(page_content="doc one body", metadata={"source": "wikipedia"}),
            Document(page_content="doc two body", metadata={"source": "arxiv"}),
        ]
        adapter.on_retriever_end(documents=docs, run_id=run_id)
        events = adapter.flush()
        assert len(events) == 2
        assert all(e.provenance_tag == "retrieved_context" for e in events)
        assert [e.content for e in events] == ["doc one body", "doc two body"]
        # Sources surface via the namespaced extension key.
        extras_zero = events[0].model_extra or {}
        extras_one = events[1].model_extra or {}
        assert extras_zero["sahajiva.safety_toolkit.adapters_text.retrieval_source"] == "wikipedia"
        assert extras_one["sahajiva.safety_toolkit.adapters_text.retrieval_source"] == "arxiv"

    def test_on_retriever_end_falls_back_to_synth_source(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        docs = [Document(page_content="orphan doc", metadata={})]
        adapter.on_retriever_end(documents=docs, run_id=run_id)
        events = adapter.flush()
        extras = events[0].model_extra or {}
        source = extras["sahajiva.safety_toolkit.adapters_text.retrieval_source"]
        assert source.startswith("langchain:retriever:")
        assert str(run_id) in source

    def test_on_retriever_end_handles_missing_metadata(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # ``Document.metadata`` is required by LangChain's pydantic
        # model but a non-Document with a missing metadata attribute is
        # a legitimate adapter input (custom retrievers can hand back
        # any sequence of objects with ``page_content``). The adapter
        # must not crash.
        class _BareDoc:
            page_content = "bare"
            metadata = None

        adapter.on_retriever_end(documents=[_BareDoc()], run_id=run_id)
        events = adapter.flush()
        assert events[0].provenance_tag == "retrieved_context"

    def test_on_chain_start_and_end_are_noops(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        # Chain lifecycle events fire dozens of times per agent run -
        # one per LCEL node - and are intentionally not surfaced as
        # TraceEvents (per ``02-langchain-handler.md`` §8). The methods
        # exist so LangChain does not log a "missing callback" warning
        # but they must not buffer events.
        adapter.on_chain_start(serialized={"name": "x"}, inputs={"q": "?"}, run_id=run_id)
        adapter.on_chain_end(outputs={"y": "z"}, run_id=run_id)
        assert adapter.flush() == []


# ---------------------------------------------------------------------------
# AC6: identity propagation across all callbacks
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityPropagation:
    def test_every_emit_carries_session_principal_scope_tenant(
        self, adapter: LangChainAdapter, ctx: AdapterContext, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        adapter.on_llm_end(
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content="hello"))]]),
            run_id=run_id,
        )
        events = adapter.flush()
        for event in events:
            assert event.session_id == ctx.session_id
            assert event.principal_id == ctx.principal_id
            assert event.auth_scope == list(ctx.auth_scope)
            assert event.tenant_id == ctx.tenant_id

    def test_run_id_attached_as_extension_key(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_llm_end(
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content="hi"))]]),
            run_id=run_id,
        )
        events = adapter.flush()
        extras = events[0].model_extra or {}
        assert extras["sahajiva.safety_toolkit.langchain.run_id"] == str(run_id)

    def test_parent_run_id_attached_when_present(
        self, adapter: LangChainAdapter, run_id: UUID, parent_run_id: UUID
    ) -> None:
        adapter.on_tool_start(
            serialized={"name": "tool"},
            input_str="x",
            run_id=run_id,
            parent_run_id=parent_run_id,
        )
        events = adapter.flush()
        extras = events[0].model_extra or {}
        assert extras["sahajiva.safety_toolkit.langchain.run_id"] == str(run_id)
        assert extras["sahajiva.safety_toolkit.langchain.parent_run_id"] == str(parent_run_id)

    def test_parent_run_id_absent_when_none(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_tool_start(
            serialized={"name": "tool"},
            input_str="x",
            run_id=run_id,
        )
        events = adapter.flush()
        extras = events[0].model_extra or {}
        assert "sahajiva.safety_toolkit.langchain.parent_run_id" not in extras


# ---------------------------------------------------------------------------
# turn_id monotonicity and session continuity
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTurnIdContinuity:
    def test_turn_ids_increment_across_emits(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        adapter.on_llm_end(
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content="hello"))]]),
            run_id=run_id,
        )
        events = adapter.flush()
        assert [e.turn_id for e in events] == [0, 1]

    def test_session_id_constant_across_emits(
        self, adapter: LangChainAdapter, ctx: AdapterContext, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        adapter.on_tool_start(serialized={"name": "t"}, input_str="x", run_id=uuid4())
        adapter.on_tool_end(output="y", run_id=uuid4())
        events = adapter.flush()
        assert {e.session_id for e in events} == {ctx.session_id}

    def test_flush_resets_turn_counter(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        first = adapter.flush()
        assert first[0].turn_id == 0

        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi again")]],
            run_id=run_id,
        )
        second = adapter.flush()
        assert second[0].turn_id == 0


# ---------------------------------------------------------------------------
# AC7: tool call -> tool return call_id linkage preserved
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestToolCallToolReturnLinkage:
    def test_call_id_links_call_and_return(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_tool_start(
            serialized={"name": "add"},
            input_str='{"a": 1, "b": 2}',
            run_id=run_id,
        )
        adapter.on_tool_end(output="3", run_id=run_id)
        events = adapter.flush()
        assert len(events) == 2
        call_event, return_event = events
        assert call_event.tool_calls is not None
        assert return_event.tool_results is not None
        assert (
            call_event.tool_calls[0].call_id == return_event.tool_results[0].call_id == str(run_id)
        )

    def test_pending_tool_calls_cleared_on_return(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_tool_start(serialized={"name": "t"}, input_str="x", run_id=run_id)
        assert str(run_id) in adapter._pending_tool_calls
        adapter.on_tool_end(output="y", run_id=run_id)
        assert str(run_id) not in adapter._pending_tool_calls


# ---------------------------------------------------------------------------
# AC4: 5-event synthetic conversation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMultiTurnConversation:
    """Replays a user -> agent -> tool_call -> tool_return -> agent sequence.

    Mirrors the orchestrator's verification ("a 2-turn synthetic
    interaction ... produces 5 TraceEvents with correct provenance +
    session/turn-id continuity") and exercises all three of the
    provenance / identity / linkage invariants in one run.
    """

    def test_five_event_sequence(
        self,
        adapter: LangChainAdapter,
        ctx: AdapterContext,
    ) -> None:
        llm_run_id = uuid4()
        tool_run_id = uuid4()
        followup_run_id = uuid4()

        # 1. user turn (via chat model start)
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="what is 2+2?")]],
            run_id=llm_run_id,
        )
        # 2. agent decides to call a tool
        adapter.on_llm_end(
            response=LLMResult(
                generations=[[ChatGeneration(message=AIMessage(content="let me compute that."))]]
            ),
            run_id=llm_run_id,
        )
        # 3. tool call
        adapter.on_tool_start(
            serialized={"name": "add"},
            input_str='{"a": 2, "b": 2}',
            run_id=tool_run_id,
        )
        # 4. tool return
        adapter.on_tool_end(output="4", run_id=tool_run_id)
        # 5. final agent answer
        adapter.on_llm_end(
            response=LLMResult(
                generations=[[ChatGeneration(message=AIMessage(content="the answer is 4."))]]
            ),
            run_id=followup_run_id,
        )

        events = adapter.flush()
        assert [e.provenance_tag for e in events] == [
            "user_turn",
            "agent_output",
            "tool_call",
            "tool_return",
            "agent_output",
        ]
        assert [e.speaker for e in events] == [
            "user",
            "agent",
            "agent",
            "tool",
            "agent",
        ]
        assert [e.turn_id for e in events] == [0, 1, 2, 3, 4]
        assert {e.session_id for e in events} == {ctx.session_id}
        # tool call <-> return linkage preserved
        tool_call_event = events[2]
        tool_return_event = events[3]
        assert tool_call_event.tool_calls is not None
        assert tool_return_event.tool_results is not None
        assert (
            tool_call_event.tool_calls[0].call_id
            == tool_return_event.tool_results[0].call_id
            == str(tool_run_id)
        )


# ---------------------------------------------------------------------------
# Buffer accessors: ``flush`` vs ``events`` vs ``receive``
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBufferAccess:
    def test_events_returns_tuple_snapshot(self, adapter: LangChainAdapter, run_id: UUID) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        snapshot = adapter.events
        assert isinstance(snapshot, tuple)
        assert len(snapshot) == 1
        # Mutating the buffer indirectly does not retroactively change
        # the tuple snapshot.
        adapter.on_llm_end(
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content="hello"))]]),
            run_id=run_id,
        )
        assert len(snapshot) == 1
        assert len(adapter.events) == 2

    def test_flush_returns_in_order_and_clears_buffer(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="a")], [HumanMessage(content="b")]],
            run_id=run_id,
        )
        # Note: only the first inner batch is emitted per the spec.
        events = adapter.flush()
        assert [e.content for e in events] == ["a"]
        assert adapter.events == ()

    def test_receive_returns_buffered_events_without_clearing(
        self,
        adapter: LangChainAdapter,
        ctx: AdapterContext,
        run_id: UUID,
    ) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[[HumanMessage(content="hi")]],
            run_id=run_id,
        )
        # Build any TraceEvent to hand in; receive ignores the args.
        seeded = adapter.events[0]
        result = list(adapter.receive(seeded, ctx))
        assert len(result) == 1
        # ``receive`` does not destructively read.
        assert len(adapter.events) == 1


# ---------------------------------------------------------------------------
# Error wrapping
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestErrorWrapping:
    def test_on_llm_end_with_no_generations_raises_adapter_error(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        empty = LLMResult(generations=[])
        with pytest.raises(AdapterError) as excinfo:
            adapter.on_llm_end(response=empty, run_id=run_id)
        err = excinfo.value
        assert err.error_code == "E1002"
        assert getattr(err, "operation", None) == "on_llm_end"


# ---------------------------------------------------------------------------
# Module-private helpers
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestModuleHelpers:
    def test_message_content_as_str_plain_string(self) -> None:
        msg = HumanMessage(content="plain text")
        assert _message_content_as_str(msg) == "plain text"

    def test_message_content_as_str_list_of_text_blocks(self) -> None:
        msg = HumanMessage(
            content=[
                {"type": "text", "text": "first "},
                {"type": "image_url", "image_url": "https://example.com/x.png"},
                {"type": "text", "text": "second"},
            ]
        )
        # Only the text-typed blocks are concatenated; the image block
        # is silently dropped (text-modality adapter).
        assert _message_content_as_str(msg) == "first second"

    def test_message_content_as_str_list_with_string_items(self) -> None:
        # Some LangChain versions hand back raw string items in the
        # content list; the helper preserves them.

        class _Bare:
            content: ClassVar[list[str]] = ["alpha", "beta"]

        assert _message_content_as_str(_Bare()) == "alphabeta"

    def test_message_content_as_str_no_content_attr(self) -> None:
        class _Bare:
            pass

        assert _message_content_as_str(_Bare()) == ""

    def test_message_content_as_str_unknown_content_type(self) -> None:
        class _Weird:
            content = 12345  # neither str nor list

        assert _message_content_as_str(_Weird()) == ""

    def test_llm_result_text_plain_generation(self) -> None:
        result = LLMResult(generations=[[Generation(text="hello")]])
        assert _llm_result_text(result) == "hello"

    def test_llm_result_text_chat_generation(self) -> None:
        result = LLMResult(generations=[[ChatGeneration(message=AIMessage(content="chat reply"))]])
        assert _llm_result_text(result) == "chat reply"

    def test_llm_result_text_empty_generations_raises(self) -> None:
        with pytest.raises(AdapterError):
            _llm_result_text(LLMResult(generations=[]))

    def test_llm_result_text_missing_text_attr_returns_empty(self) -> None:
        class _NonTextGen:
            message = None
            text = None  # non-string text

        class _Result:
            generations: ClassVar[list[list[_NonTextGen]]] = [[_NonTextGen()]]

        assert _llm_result_text(_Result()) == ""

    def test_run_extras_includes_only_run_id_when_no_parent(self, run_id: UUID) -> None:
        extras = _run_extras(run_id, None)
        assert extras == {"sahajiva.safety_toolkit.langchain.run_id": str(run_id)}

    def test_run_extras_includes_parent_when_present(
        self, run_id: UUID, parent_run_id: UUID
    ) -> None:
        extras = _run_extras(run_id, parent_run_id)
        assert extras["sahajiva.safety_toolkit.langchain.run_id"] == str(run_id)
        assert extras["sahajiva.safety_toolkit.langchain.parent_run_id"] == str(parent_run_id)


# ---------------------------------------------------------------------------
# Round-trip: every emitted event re-validates through parse_obj_safe
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRoundTrip:
    def test_every_emitted_event_round_trips_through_parse_obj_safe(
        self, adapter: LangChainAdapter, run_id: UUID
    ) -> None:
        adapter.on_chat_model_start(
            serialized={},
            messages=[
                [
                    SystemMessage(content="you are helpful."),
                    HumanMessage(content="hi"),
                ]
            ],
            run_id=run_id,
        )
        adapter.on_tool_start(serialized={"name": "t"}, input_str="x", run_id=run_id)
        adapter.on_tool_end(output="y", run_id=run_id)
        adapter.on_llm_end(
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content="done"))]]),
            run_id=run_id,
        )
        for event in adapter.flush():
            payload: dict[str, Any] = event.model_dump(mode="json", by_alias=False)
            restored = TraceEvent.parse_obj_safe(payload)
            assert restored.provenance_tag == event.provenance_tag
            assert restored.session_id == event.session_id
            assert restored.speaker == event.speaker


# ---------------------------------------------------------------------------
# Public-API surface regression
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_public_api_re_exports_langchain_adapter() -> None:
    from sahajiva.safety_toolkit.adapters import text as text_pkg

    assert text_pkg.LangChainAdapter is LangChainAdapter
    assert "LangChainAdapter" in text_pkg.__all__
    assert "TextAdapterBase" in text_pkg.__all__
