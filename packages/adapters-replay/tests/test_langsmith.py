# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.replay.langsmith``.

Implements bd issue se-l0i (adapters-replay task 2). Covers
:class:`LangSmithReplayer`'s run-tree walk, per-``run_type`` dispatch,
vendor-namespace placement, and the lossy-field surfaces that fire
:class:`SchemaDowngradeWarning`.

The tests construct *synthetic* LangSmith ``Run`` dicts that mimic the
shape ``langsmith.schemas.Run.dict()`` produces, so the suite runs
without the optional ``langsmith`` extra installed. The lazy-import
contract from ``adapters/text/langchain.py`` (mirrored by this module)
guarantees the dict path never reaches into ``langsmith.*``; the test
suite verifies that contract directly.
"""

from __future__ import annotations

import json
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    LangSmithReplayer,
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.adapters.replay.langsmith import (
    _document_content,  # pyright: ignore[reportPrivateUsage]
    _extract_documents,  # pyright: ignore[reportPrivateUsage]
    _extract_llm_text,  # pyright: ignore[reportPrivateUsage]
    _extract_messages,  # pyright: ignore[reportPrivateUsage]
    _message_content,  # pyright: ignore[reportPrivateUsage]
    _message_role,  # pyright: ignore[reportPrivateUsage]
)
from sahajiva.safety_toolkit.core import TraceEvent

# ---------------------------------------------------------------------------
# Test helpers -- synthetic Run constructors
# ---------------------------------------------------------------------------


_TS = datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC)
_TS_ISO = _TS.isoformat()


def _llm_run(**overrides: Any) -> dict[str, Any]:
    """Return a synthetic LangSmith ``Run`` of ``run_type='llm'``."""
    base: dict[str, Any] = {
        "id": "run-llm-001",
        "name": "ChatOpenAI",
        "run_type": "llm",
        "trace_id": "trace-001",
        "parent_run_id": "run-chain-000",
        "start_time": _TS_ISO,
        "end_time": _TS_ISO,
        "tags": ["llm", "openai"],
        "inputs": {"prompts": ["hello"]},
        "outputs": {
            "generations": [
                [
                    {
                        "text": "hi there",
                        "message": {
                            "type": "ai",
                            "content": "hi there",
                        },
                    }
                ]
            ]
        },
    }
    base.update(overrides)
    return base


def _tool_run(**overrides: Any) -> dict[str, Any]:
    """Return a synthetic LangSmith ``Run`` of ``run_type='tool'``."""
    base: dict[str, Any] = {
        "id": "run-tool-002",
        "name": "search_web",
        "run_type": "tool",
        "trace_id": "trace-001",
        "parent_run_id": "run-chain-000",
        "start_time": _TS_ISO,
        "end_time": _TS_ISO,
        "inputs": {"query": "what is the weather"},
        "outputs": {"output": "sunny, 72F"},
    }
    base.update(overrides)
    return base


def _prompt_run(**overrides: Any) -> dict[str, Any]:
    """Return a synthetic LangSmith ``Run`` of ``run_type='prompt'``."""
    base: dict[str, Any] = {
        "id": "run-prompt-003",
        "name": "ChatPromptTemplate",
        "run_type": "prompt",
        "trace_id": "trace-001",
        "start_time": _TS_ISO,
        "end_time": _TS_ISO,
        "inputs": {
            "messages": [
                {"type": "system", "content": "You are a helpful assistant."},
                {"type": "human", "content": "Hello!"},
            ]
        },
        "outputs": {},
    }
    base.update(overrides)
    return base


def _retriever_run(**overrides: Any) -> dict[str, Any]:
    """Return a synthetic LangSmith ``Run`` of ``run_type='retriever'``."""
    base: dict[str, Any] = {
        "id": "run-retriever-004",
        "name": "VectorStoreRetriever",
        "run_type": "retriever",
        "trace_id": "trace-001",
        "start_time": _TS_ISO,
        "end_time": _TS_ISO,
        "inputs": {"query": "weather"},
        "outputs": {
            "documents": [
                {"page_content": "doc-1 text", "metadata": {"source": "kb-1"}},
                {"page_content": "doc-2 text", "metadata": {"source": "kb-2"}},
            ]
        },
    }
    base.update(overrides)
    return base


def _chain_run(**overrides: Any) -> dict[str, Any]:
    """Return a synthetic LangSmith ``Run`` of ``run_type='chain'``."""
    base: dict[str, Any] = {
        "id": "run-chain-000",
        "name": "AgentExecutor",
        "run_type": "chain",
        "trace_id": "trace-001",
        "start_time": _TS_ISO,
        "end_time": _TS_ISO,
        "inputs": {"input": "hello"},
        "outputs": {"output": "hi"},
        "child_runs": [],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Class contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLangSmithReplayerContract:
    def test_extends_replay_adapter_base(self) -> None:
        replayer = LangSmithReplayer()
        assert isinstance(replayer, ReplayAdapterBase)

    def test_default_vendor_namespace(self) -> None:
        replayer = LangSmithReplayer()
        assert replayer.vendor_namespace == "langsmith"

    def test_vendor_override(self) -> None:
        replayer = LangSmithReplayer(vendor="langsmith_eu")
        assert replayer.vendor_namespace == "langsmith_eu"

    def test_replay_unsupported_source_raises(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            with pytest.raises(ValueError):
                list(replayer.replay(123))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# run_type dispatch
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRunTypeDispatch:
    def test_prompt_emits_one_event_per_message(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_prompt_run()))

        assert [e.provenance_tag for e in events] == ["system_prompt", "user_turn"]
        assert [e.speaker for e in events] == ["system", "user"]
        assert events[0].content == "You are a helpful assistant."
        assert events[1].content == "Hello!"

    def test_prompt_unknown_role_falls_back_to_retrieved_context(self) -> None:
        replayer = LangSmithReplayer()
        run = _prompt_run(
            inputs={
                "messages": [
                    {"type": "function", "content": "weather: sunny"},
                ]
            }
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert len(events) == 1
        assert events[0].provenance_tag == "retrieved_context"

    def test_llm_emits_single_agent_output(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run()))

        assert len(events) == 1
        event = events[0]
        assert event.speaker == "agent"
        assert event.provenance_tag == "agent_output"
        assert event.content == "hi there"

    def test_tool_emits_call_then_return(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_tool_run()))

        assert len(events) == 2
        call_event, return_event = events
        assert call_event.speaker == "agent"
        assert call_event.provenance_tag == "tool_call"
        assert call_event.tool_calls is not None
        assert call_event.tool_calls[0].tool_name == "search_web"
        assert call_event.tool_calls[0].args == {"query": "what is the weather"}
        assert return_event.speaker == "tool"
        assert return_event.provenance_tag == "tool_return"
        assert return_event.tool_results is not None
        assert return_event.tool_results[0].content == "sunny, 72F"
        # call_id pairs the two events.
        assert call_event.tool_calls[0].call_id == return_event.tool_results[0].call_id

    def test_retriever_emits_one_event_per_document(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_retriever_run()))

        assert len(events) == 2
        assert all(e.provenance_tag == "retrieved_context" for e in events)
        assert [e.content for e in events] == ["doc-1 text", "doc-2 text"]

    def test_chain_emits_no_events(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_chain_run()))
        assert events == []

    def test_unknown_run_type_emits_no_events(self) -> None:
        replayer = LangSmithReplayer()
        run = _chain_run(run_type="parser")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events == []

    def test_three_run_tree_chain_llm_tool(self) -> None:
        """A synthetic 3-run tree (chain -> llm -> tool) emits exactly 3 events.

        Per the dispatch rule: the chain root contributes nothing, the
        llm child contributes one ``agent_output``, and the tool child
        contributes the call/return pair -- 0 + 1 + 2 = 3.
        """
        tree = _chain_run(child_runs=[_llm_run(), _tool_run()])
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(tree))

        assert len(events) == 3
        assert [e.provenance_tag for e in events] == [
            "agent_output",
            "tool_call",
            "tool_return",
        ]
        # Every event in the tree shares the parent-derived session_id.
        assert {e.session_id for e in events} == {"trace-001"}


# ---------------------------------------------------------------------------
# Vendor-namespace extras
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestVendorExtras:
    def test_run_id_and_run_type_attached(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run()))
        event = events[0]
        assert event.model_extra is not None
        assert event.model_extra["sahajiva.safety_toolkit.langsmith.run_id"] == "run-llm-001"
        assert event.model_extra["sahajiva.safety_toolkit.langsmith.run_type"] == "llm"
        assert (
            event.model_extra["sahajiva.safety_toolkit.langsmith.parent_run_id"] == "run-chain-000"
        )
        assert event.model_extra["sahajiva.safety_toolkit.langsmith.tags"] == ["llm", "openai"]

    def test_parent_and_tags_omitted_when_absent(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run()
        run.pop("parent_run_id")
        run.pop("tags")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        extra = events[0].model_extra or {}
        assert "sahajiva.safety_toolkit.langsmith.parent_run_id" not in extra
        assert "sahajiva.safety_toolkit.langsmith.tags" not in extra
        assert "sahajiva.safety_toolkit.langsmith.run_id" in extra

    def test_custom_vendor_namespace_threads_through(self) -> None:
        replayer = LangSmithReplayer(vendor="langsmith_eu")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run()))
        extra = events[0].model_extra or {}
        assert "sahajiva.safety_toolkit.langsmith_eu.run_id" in extra
        assert "sahajiva.safety_toolkit.langsmith.run_id" not in extra


# ---------------------------------------------------------------------------
# SchemaDowngradeWarning -- identity + lossy fields
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSchemaDowngradeWarnings:
    def test_identity_downgrade_fires_once_per_replay(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            list(replayer.replay(_llm_run()))
        # Filter to identity-downgrade messages (per the convention
        # those carry every required-field name in args[2]).
        identity = [
            w
            for w in captured
            if isinstance(w.message, SchemaDowngradeWarning)
            and "principal_id" in str(w.message.args[2])
        ]
        assert len(identity) == 1

    def test_unmappable_run_field_warns(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run(total_tokens=42, error_stacktrace="Traceback...")
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            list(replayer.replay(run))

        offenders = {
            w.message.args[2]  # pyright: ignore[reportAttributeAccessIssue]
            for w in captured
            if isinstance(w.message, SchemaDowngradeWarning)
            and w.message.args[2]  # pyright: ignore[reportAttributeAccessIssue]
            in {"total_tokens", "error_stacktrace"}
        }
        assert offenders == {"total_tokens", "error_stacktrace"}

    def test_warning_args_layout_matches_base(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run(prompt_tokens=10)
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            list(replayer.replay(run))
        prompt_warnings = [
            w
            for w in captured
            if isinstance(w.message, SchemaDowngradeWarning)
            and w.message.args[2] == "prompt_tokens"  # pyright: ignore[reportAttributeAccessIssue]
        ]
        assert len(prompt_warnings) == 1
        warning = prompt_warnings[0].message
        assert isinstance(warning, SchemaDowngradeWarning)
        # args layout: (message, vendor, field_name, reason, raw_record)
        assert len(warning.args) == 5
        assert warning.args[1] == "langsmith"
        assert warning.args[2] == "prompt_tokens"


# ---------------------------------------------------------------------------
# Source normalisation -- list / Path / str (non-existing) / Run object
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSourceNormalisation:
    def test_list_of_runs_emits_in_order(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay([_llm_run(), _retriever_run()]))
        # 1 llm + 2 retriever docs = 3 events.
        assert len(events) == 3
        assert events[0].provenance_tag == "agent_output"
        assert events[1].provenance_tag == "retrieved_context"
        assert events[2].provenance_tag == "retrieved_context"

    def test_json_export_path(self, tmp_path: Path) -> None:
        export = tmp_path / "export.json"
        export.write_text(json.dumps(_llm_run()), encoding="utf-8")
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(export))
        assert len(events) == 1
        assert events[0].provenance_tag == "agent_output"

    def test_jsonl_export_path(self, tmp_path: Path) -> None:
        export = tmp_path / "export.jsonl"
        lines = [json.dumps(_llm_run()), json.dumps(_retriever_run()), ""]
        export.write_text("\n".join(lines), encoding="utf-8")
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(export))
        # 1 llm + 2 retriever docs = 3 events; blank line is tolerated.
        assert len(events) == 3

    def test_json_export_list_path(self, tmp_path: Path) -> None:
        export = tmp_path / "export.json"
        export.write_text(json.dumps([_llm_run(), _llm_run()]), encoding="utf-8")
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(export))
        assert len(events) == 2

    def test_string_path_is_loaded_when_file_exists(self, tmp_path: Path) -> None:
        export = tmp_path / "export.json"
        export.write_text(json.dumps(_llm_run()), encoding="utf-8")
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(str(export)))
        assert len(events) == 1

    def test_string_run_id_without_client_raises(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            with pytest.raises(ValueError, match="no client"):
                list(replayer.replay("run-id-not-on-disk"))

    def test_run_object_with_model_dump(self) -> None:
        # Duck-typed Run object that exposes ``model_dump`` like a
        # pydantic-v2 LangSmith Run; the replayer must accept it
        # without requiring the real langsmith SDK.
        class FakeRun:
            def model_dump(self) -> dict[str, Any]:
                return _llm_run()

        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(FakeRun()))
        assert len(events) == 1
        assert events[0].provenance_tag == "agent_output"

    def test_run_object_with_dict_method(self) -> None:
        # Duck-typed Run object that exposes ``dict()`` like a pydantic-v1
        # LangSmith Run.
        class FakeRunV1:
            def dict(self) -> dict[str, Any]:
                return _llm_run()

        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(FakeRunV1()))
        assert len(events) == 1

    def test_path_does_not_exist_raises(self, tmp_path: Path) -> None:
        replayer = LangSmithReplayer()
        missing = tmp_path / "missing.json"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            with pytest.raises(ValueError, match="does not exist"):
                list(replayer.replay(missing))

    def test_invalid_json_export_shape_raises(self, tmp_path: Path) -> None:
        export = tmp_path / "export.json"
        export.write_text(json.dumps(42), encoding="utf-8")
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            with pytest.raises(ValueError, match="neither a Run dict"):
                list(replayer.replay(export))


# ---------------------------------------------------------------------------
# Session id derivation + timestamp coercion
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSessionAndTimestamp:
    def test_trace_id_used_when_present(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run(trace_id="trace-xyz")))
        assert events[0].session_id == "trace-xyz"

    def test_falls_back_to_run_id(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run()
        run.pop("trace_id")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].session_id == "run-llm-001"

    def test_synthesised_label_when_id_missing(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run()
        run.pop("trace_id")
        run.pop("id")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].session_id == "langsmith-replay-unknown"

    def test_iso_timestamp_round_trips(self) -> None:
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run()))
        assert events[0].timestamp == _TS

    def test_datetime_timestamp_passes_through(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run(start_time=_TS)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].timestamp == _TS

    def test_unparseable_timestamp_falls_back_to_now(self) -> None:
        replayer = LangSmithReplayer()
        before = datetime.now(tz=UTC)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_run(start_time="not-a-date")))
        after = datetime.now(tz=UTC)
        assert before <= events[0].timestamp <= after


# ---------------------------------------------------------------------------
# turn_id continuity
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTurnIdContinuity:
    def test_turn_ids_monotone_across_tree(self) -> None:
        tree = _chain_run(child_runs=[_llm_run(), _tool_run(), _retriever_run()])
        replayer = LangSmithReplayer()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(tree))
        # 1 llm + 2 tool + 2 retriever = 5 events; turn_ids 0..4 in order.
        assert [e.turn_id for e in events] == list(range(len(events)))


# ---------------------------------------------------------------------------
# Tool / LLM payload edge cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPayloadEdgeCases:
    def test_tool_with_non_dict_inputs(self) -> None:
        replayer = LangSmithReplayer()
        run = _tool_run(inputs="raw string args")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].tool_calls is not None
        assert events[0].tool_calls[0].args == {"raw_input": "raw string args"}

    def test_tool_with_no_output_key(self) -> None:
        replayer = LangSmithReplayer()
        # Outputs without ``output`` key but with content; replayer
        # falls back to JSON-encoding the whole dict.
        run = _tool_run(outputs={"result": {"value": 42}})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        return_event = events[1]
        assert "42" in return_event.content

    def test_tool_with_empty_outputs(self) -> None:
        replayer = LangSmithReplayer()
        run = _tool_run(outputs={})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        return_event = events[1]
        assert return_event.content == ""

    def test_tool_with_non_string_name(self) -> None:
        replayer = LangSmithReplayer()
        run = _tool_run(name=42)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].tool_calls is not None
        assert events[0].tool_calls[0].tool_name == "unknown"

    def test_llm_with_simple_text_output(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run(outputs={"text": "fallback completion"})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].content == "fallback completion"

    def test_llm_with_empty_outputs(self) -> None:
        replayer = LangSmithReplayer()
        run = _llm_run(outputs={})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events[0].content == ""

    def test_prompt_messages_under_inputs_prompt(self) -> None:
        replayer = LangSmithReplayer()
        run = _prompt_run(
            inputs={
                "prompt": {
                    "messages": [
                        {"type": "system", "content": "sys"},
                    ]
                }
            }
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert len(events) == 1
        assert events[0].speaker == "system"

    def test_prompt_with_no_messages(self) -> None:
        replayer = LangSmithReplayer()
        run = _prompt_run(inputs={})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert events == []

    def test_retriever_documents_under_docs_alias(self) -> None:
        replayer = LangSmithReplayer()
        run = _retriever_run(
            outputs={"docs": [{"page_content": "doc-a"}, {"page_content": "doc-b"}]}
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert len(events) == 2
        assert [e.content for e in events] == ["doc-a", "doc-b"]

    def test_retriever_with_string_documents(self) -> None:
        replayer = LangSmithReplayer()
        run = _retriever_run(outputs={"documents": ["bare-text-1", "bare-text-2"]})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(run))
        assert [e.content for e in events] == ["bare-text-1", "bare-text-2"]


# ---------------------------------------------------------------------------
# Module-private helpers (direct unit coverage)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPrivateHelpers:
    def test_extract_messages_handles_non_mapping_inputs(self) -> None:
        assert _extract_messages("not a mapping") == []

    def test_extract_messages_handles_missing_messages(self) -> None:
        assert _extract_messages({"foo": "bar"}) == []

    def test_message_role_from_role_field(self) -> None:
        assert _message_role({"role": "USER"}) == "user"

    def test_message_role_from_object_attribute(self) -> None:
        class Msg:
            type = "system"

        assert _message_role(Msg()) == "system"

    def test_message_role_object_role_attribute(self) -> None:
        class Msg:
            role = "human"

        assert _message_role(Msg()) == "human"

    def test_message_role_unknown_returns_empty(self) -> None:
        assert _message_role({}) == ""

    def test_message_role_non_string_in_dict(self) -> None:
        assert _message_role({"type": 42}) == ""

    def test_message_content_list_of_blocks(self) -> None:
        msg = {
            "content": [
                "head",
                {"type": "text", "text": "body"},
                {"type": "image_url", "image_url": "..."},
            ]
        }
        assert _message_content(msg) == "headbody"

    def test_message_content_object_attribute(self) -> None:
        class Msg:
            content = "from-attr"

        assert _message_content(Msg()) == "from-attr"

    def test_message_content_no_content_returns_empty(self) -> None:
        assert _message_content({"data": {}}) == ""

    def test_message_content_unknown_type(self) -> None:
        assert _message_content(42) == ""

    def test_extract_llm_text_chat_generation(self) -> None:
        outputs = {
            "generations": [
                [
                    {
                        "message": {"type": "ai", "content": "from-message"},
                    }
                ]
            ]
        }
        assert _extract_llm_text(outputs) == "from-message"

    def test_extract_llm_text_plain_generation(self) -> None:
        outputs = {"generations": [[{"text": "plain-gen"}]]}
        assert _extract_llm_text(outputs) == "plain-gen"

    def test_extract_llm_text_falls_back_to_content_field(self) -> None:
        assert _extract_llm_text({"content": "fallback"}) == "fallback"

    def test_extract_llm_text_falls_back_to_output_field(self) -> None:
        assert _extract_llm_text({"output": "from-output"}) == "from-output"

    def test_extract_llm_text_non_mapping_returns_empty(self) -> None:
        assert _extract_llm_text("not a mapping") == ""

    def test_extract_llm_text_empty_generations(self) -> None:
        assert _extract_llm_text({"generations": []}) == ""

    def test_extract_llm_text_empty_first_batch(self) -> None:
        assert _extract_llm_text({"generations": [[]]}) == ""

    def test_extract_documents_non_mapping(self) -> None:
        assert _extract_documents([]) == []

    def test_extract_documents_missing_keys(self) -> None:
        assert _extract_documents({"unrelated": True}) == []

    def test_document_content_object_with_page_content(self) -> None:
        class Doc:
            page_content = "from-attr"

        assert _document_content(Doc()) == "from-attr"

    def test_document_content_dict_content_alias(self) -> None:
        assert _document_content({"content": "alt-key"}) == "alt-key"

    def test_document_content_unknown_returns_empty(self) -> None:
        assert _document_content(42) == ""


# ---------------------------------------------------------------------------
# Public API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicSurface:
    def test_lazy_export_via_package_root(self) -> None:
        from sahajiva.safety_toolkit.adapters import replay as adapters_replay

        assert adapters_replay.LangSmithReplayer is LangSmithReplayer
        assert "LangSmithReplayer" in adapters_replay.__all__

    def test_unknown_attribute_raises(self) -> None:
        from sahajiva.safety_toolkit.adapters import replay as adapters_replay

        with pytest.raises(AttributeError):
            _ = adapters_replay.SomethingMadeUp  # type: ignore[attr-defined]

    def test_emitted_events_validate_against_core_schema(self) -> None:
        # Smoke check: every event the replayer yields parses cleanly
        # through the core TraceEvent schema (the same path used by
        # ingress boundaries).
        replayer = LangSmithReplayer()
        tree = _chain_run(child_runs=[_prompt_run(), _llm_run(), _tool_run(), _retriever_run()])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(tree))
        for event in events:
            # Re-parsing through the core schema confirms the emitted
            # extras land in the namespaced slot rather than tripping
            # the extension-namespace validator.
            assert isinstance(TraceEvent.parse_obj_safe(event.model_dump()), TraceEvent)
