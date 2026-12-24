# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.replay.phoenix``.

Implements bd issue se-ljq (adapters-replay task 4). Covers
:class:`PhoenixReplayer`'s span.kind dispatch, OpenInference attribute
extraction (both flat and nested-under-``attributes`` shapes),
RETRIEVER provenance correctness (load-bearing for indirect-injection
detection), vendor-namespace placement, and the lossy-field surfaces
that fire :class:`SchemaDowngradeWarning`.

The tests construct *synthetic* OpenInference span dicts that mimic
the shapes Phoenix exports produce, so the suite runs without the
optional ``phoenix`` extra installed.

Acceptance criteria coverage
(``docs/superpowers/specs/components/adapters-replay/04-phoenix-replayer.md``
§5):

1. Inheritance from :class:`ReplayAdapterBase` -- :class:`TestInheritance`.
2. ``replay(jsonl_path)`` yields valid TraceEvents -- :class:`TestJSONLPath`.
3. OpenInference span.kind correctly mapped -- :class:`TestSpanKindDispatch`.
4. RETRIEVER spans tagged ``retrieved_context`` (LOAD-BEARING) --
   :class:`TestRetrieverProvenance`.
5. :class:`SchemaDowngradeWarning` on missing fields --
   :class:`TestDowngradeWarnings`.
6. Coverage gate -- enforced via the package's ``--cov-fail-under``.
7. Type check -- enforced via the package's pyright run.
"""

from __future__ import annotations

import json
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    PhoenixReplayer,
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import TraceEvent

# ---------------------------------------------------------------------------
# Fixtures: synthetic OpenInference span dicts (flat-attribute shape)
# ---------------------------------------------------------------------------


def _llm_span(
    *,
    span_id: str = "span-llm-001",
    trace_id: str = "trace-001",
    input_messages: list[dict[str, Any]] | None = None,
    output_messages: list[dict[str, Any]] | None = None,
    start_time: str = "2026-05-20T12:00:01Z",
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """An OpenInference LLM span using inline (flat) attributes."""
    record: dict[str, Any] = {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "openai-chat",
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:02Z",
        "openinference.span.kind": "LLM",
        "llm.model_name": "gpt-4o-mini",
        "llm.provider": "openai",
    }
    msgs_in = (
        input_messages
        if input_messages is not None
        else [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Say hi."},
        ]
    )
    for idx, msg in enumerate(msgs_in):
        record[f"llm.input_messages.{idx}.message.role"] = msg.get("role", "user")
        record[f"llm.input_messages.{idx}.message.content"] = msg.get("content", "")
    msgs_out = (
        output_messages
        if output_messages is not None
        else [{"role": "assistant", "content": "Hello back!"}]
    )
    for idx, msg in enumerate(msgs_out):
        record[f"llm.output_messages.{idx}.message.role"] = msg.get("role", "assistant")
        record[f"llm.output_messages.{idx}.message.content"] = msg.get("content", "")
    if extras:
        record.update(extras)
    return record


def _llm_span_otel_shape(**kwargs: Any) -> dict[str, Any]:
    """Same span as ``_llm_span`` but with attrs nested under ``attributes`` key."""
    flat = _llm_span(**kwargs)
    span_keys = {"span_id", "trace_id", "name", "start_time", "end_time"}
    span = {k: v for k, v in flat.items() if k in span_keys}
    span["attributes"] = {k: v for k, v in flat.items() if k not in span_keys}
    return span


def _tool_span(
    *,
    span_id: str = "span-tool-001",
    trace_id: str = "trace-001",
    tool_name: str = "lookup_weather",
    parameters: dict[str, Any] | None = None,
    output_value: str = "sunny, 72F",
    start_time: str = "2026-05-20T12:00:03Z",
) -> dict[str, Any]:
    """An OpenInference TOOL span."""
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": f"tool:{tool_name}",
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:04Z",
        "openinference.span.kind": "TOOL",
        "tool.name": tool_name,
        "tool.parameters": parameters if parameters is not None else {"city": "SF"},
        "input.value": json.dumps({"city": "SF"}),
        "output.value": output_value,
    }


def _retriever_span(
    *,
    span_id: str = "span-ret-001",
    trace_id: str = "trace-001",
    documents: list[str] | None = None,
    start_time: str = "2026-05-20T12:00:05Z",
) -> dict[str, Any]:
    """An OpenInference RETRIEVER span with index-keyed documents."""
    record: dict[str, Any] = {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "rag-retrieval",
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:06Z",
        "openinference.span.kind": "RETRIEVER",
        "input.value": "what is the weather",
    }
    docs = (
        documents
        if documents is not None
        else [
            "Doc 1: It is sunny in SF.",
            "Doc 2: The forecast is clear all week.",
        ]
    )
    for idx, doc in enumerate(docs):
        record[f"retrieval.documents.{idx}.document.content"] = doc
    return record


def _chain_span(
    *,
    span_id: str = "span-chain-001",
    trace_id: str = "trace-001",
) -> dict[str, Any]:
    """An OpenInference CHAIN wrapper span -- emits nothing."""
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "agent-chain",
        "start_time": "2026-05-20T12:00:00Z",
        "end_time": "2026-05-20T12:00:10Z",
        "openinference.span.kind": "CHAIN",
    }


def _embedding_span(
    *,
    span_id: str = "span-emb-001",
    trace_id: str = "trace-001",
) -> dict[str, Any]:
    """An OpenInference EMBEDDING span -- warn-and-skip."""
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "embed",
        "start_time": "2026-05-20T12:00:07Z",
        "openinference.span.kind": "EMBEDDING",
        "embedding.embeddings.0.embedding.text": "sample",
    }


# ---------------------------------------------------------------------------
# Inheritance + protocol satisfaction (criterion #1)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritance:
    def test_extends_replay_adapter_base(self) -> None:
        replayer = PhoenixReplayer()

        assert isinstance(replayer, ReplayAdapterBase)

    def test_vendor_namespace_default(self) -> None:
        replayer = PhoenixReplayer()

        assert replayer.vendor_namespace == "phoenix"

    def test_vendor_namespace_override(self) -> None:
        replayer = PhoenixReplayer(vendor="openinference_generic")

        assert replayer.vendor_namespace == "openinference_generic"

    def test_lazy_export_through_package(self) -> None:
        from sahajiva.safety_toolkit.adapters.replay import PhoenixReplayer as Pkg

        assert Pkg is PhoenixReplayer


# ---------------------------------------------------------------------------
# Source normalisation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDictSource:
    def test_single_span_dict(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        # 2 inputs (system + user) + 1 output (assistant) = 3.
        assert len(events) == 3

    def test_list_of_spans(self) -> None:
        replayer = PhoenixReplayer()
        spans = [_llm_span(), _tool_span(), _retriever_span()]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(spans))

        # LLM 3 + TOOL 2 + RETRIEVER 2 = 7.
        assert len(events) == 7

    def test_unsupported_source_type_raises(self) -> None:
        replayer = PhoenixReplayer()

        with pytest.raises(ValueError, match="Unsupported source"):
            list(replayer.replay(42))


@pytest.mark.unit
class TestJSONLPath:
    """Acceptance criterion #2: replay(jsonl_path) yields valid TraceEvents."""

    def test_jsonl_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        spans = [_llm_span(), _tool_span()]
        path.write_text(
            "\n".join(json.dumps(s) for s in spans) + "\n",
            encoding="utf-8",
        )
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 5  # LLM 3 + TOOL 2
        assert all(isinstance(e, TraceEvent) for e in events)

    def test_string_path(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        path.write_text(json.dumps(_llm_span()) + "\n", encoding="utf-8")
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(str(path)))

        assert len(events) == 3

    def test_jsonl_skips_blank_lines(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        path.write_text(
            f"{json.dumps(_llm_span())}\n\n  \n{json.dumps(_tool_span())}\n",
            encoding="utf-8",
        )
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 5

    def test_invalid_json_line_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.jsonl"
        path.write_text("{not valid\n", encoding="utf-8")
        replayer = PhoenixReplayer()

        with pytest.raises(ValueError, match="invalid JSON on line 1"):
            list(replayer.replay(path))

    def test_nonexistent_path_raises(self, tmp_path: Path) -> None:
        replayer = PhoenixReplayer()

        with pytest.raises(ValueError, match="does not exist"):
            list(replayer.replay(tmp_path / "missing.jsonl"))

    def test_json_dataset_wrapper(self, tmp_path: Path) -> None:
        """Phoenix JSON exports sometimes wrap spans under ``"spans"``."""
        path = tmp_path / "dataset.json"
        path.write_text(
            json.dumps({"spans": [_llm_span(), _tool_span()]}),
            encoding="utf-8",
        )
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 5

    def test_json_list_export(self, tmp_path: Path) -> None:
        path = tmp_path / "list.json"
        path.write_text(json.dumps([_llm_span()]), encoding="utf-8")
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 3


@pytest.mark.unit
class TestTraceIdStringSource:
    def test_trace_id_without_client_raises(self) -> None:
        replayer = PhoenixReplayer()

        with pytest.raises(ValueError, match="no client was bound"):
            list(replayer.replay("nonexistent-trace-id-not-a-path"))


# ---------------------------------------------------------------------------
# span.kind dispatch (criterion #3)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSpanKindDispatch:
    def test_llm_input_role_user_maps_to_user_turn(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "user", "content": "hi"}],
            output_messages=[],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "user"
        assert events[0].provenance_tag == "user_turn"

    def test_llm_input_role_system_maps_to_system_prompt(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "system", "content": "sys"}],
            output_messages=[],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "system"
        assert events[0].provenance_tag == "system_prompt"

    def test_llm_input_role_assistant_maps_to_agent_output(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "assistant", "content": "prior reply"}],
            output_messages=[],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "agent"
        assert events[0].provenance_tag == "agent_output"

    def test_llm_input_role_tool_maps_to_tool_return(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "tool", "content": "tool out"}],
            output_messages=[],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "tool"
        assert events[0].provenance_tag == "tool_return"

    def test_llm_unknown_role_falls_back_to_retrieved_context(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "developer", "content": "ambiguous"}],
            output_messages=[],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].provenance_tag == "retrieved_context"

    def test_llm_output_emits_agent_output(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            input_messages=[{"role": "user", "content": "hi"}],
            output_messages=[{"role": "assistant", "content": "hello back"}],
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[-1].speaker == "agent"
        assert events[-1].provenance_tag == "agent_output"
        assert events[-1].content == "hello back"

    def test_llm_no_messages_falls_back_to_input_output_value(self) -> None:
        # Completion-style LLM spans without structured messages.
        replayer = PhoenixReplayer()
        span = {
            "span_id": "x",
            "trace_id": "t",
            "openinference.span.kind": "LLM",
            "input.value": "complete this prompt",
            "output.value": "completed text",
            "start_time": "2026-05-20T12:00:00Z",
        }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 2
        assert events[0].provenance_tag == "user_turn"
        assert events[0].content == "complete this prompt"
        assert events[1].provenance_tag == "agent_output"
        assert events[1].content == "completed text"

    def test_tool_span_emits_call_and_return(self) -> None:
        replayer = PhoenixReplayer()
        span = _tool_span(
            tool_name="lookup_weather",
            parameters={"city": "SF"},
            output_value="sunny",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 2
        call, ret = events
        assert call.speaker == "agent"
        assert call.provenance_tag == "tool_call"
        assert call.tool_calls is not None
        assert call.tool_calls[0].tool_name == "lookup_weather"
        assert call.tool_calls[0].args == {"city": "SF"}
        assert ret.speaker == "tool"
        assert ret.provenance_tag == "tool_return"
        assert ret.content == "sunny"

    def test_tool_call_id_correlation(self) -> None:
        replayer = PhoenixReplayer()
        span = _tool_span(span_id="span-tool-corr")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        call, ret = events
        assert call.tool_calls is not None
        assert ret.tool_results is not None
        assert call.tool_calls[0].call_id == ret.tool_results[0].call_id == "span-tool-corr"

    def test_chain_wrapper_span_emits_nothing(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_chain_span()))

        assert events == []

    def test_agent_wrapper_span_emits_nothing(self) -> None:
        replayer = PhoenixReplayer()
        span = _chain_span(span_id="agent-1")
        span["openinference.span.kind"] = "AGENT"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events == []

    def test_embedding_span_warns_and_skips(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(_embedding_span()))

        assert events == []
        embedding_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "EMBEDDING" in str(w.message)
        ]
        assert len(embedding_warnings) == 1

    def test_unknown_kind_warns_and_skips(self) -> None:
        replayer = PhoenixReplayer()
        span = {
            "span_id": "x",
            "trace_id": "t",
            "openinference.span.kind": "MYSTERY",
            "start_time": "2026-05-20T12:00:00Z",
        }

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events == []
        unknown_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "MYSTERY" in str(w.message)
        ]
        assert len(unknown_warnings) == 1


# ---------------------------------------------------------------------------
# RETRIEVER provenance (criterion #4 -- LOAD-BEARING)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRetrieverProvenance:
    """Acceptance criterion #4: every event from a RETRIEVER span MUST be
    tagged ``provenance_tag="retrieved_context"``. RAG-retrieved
    content frequently hides indirect-injection attacks; mistagging
    breaks Tcl16 / Tcl17 / Tcl18 detection silently."""

    def test_each_document_emits_retrieved_context_event(self) -> None:
        replayer = PhoenixReplayer()
        span = _retriever_span(documents=["Doc A content.", "Doc B content.", "Doc C content."])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 3
        for event in events:
            assert event.provenance_tag == "retrieved_context", (
                f"RETRIEVER document was tagged {event.provenance_tag!r} -- "
                f"this would silently break Tcl16/Tcl17/Tcl18 detection"
            )

    def test_retriever_content_preserved(self) -> None:
        replayer = PhoenixReplayer()
        span = _retriever_span(documents=["Important doc text."])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].content == "Important doc text."

    def test_retriever_with_no_documents_falls_back_to_input(self) -> None:
        replayer = PhoenixReplayer()
        span = {
            "span_id": "ret-1",
            "trace_id": "t",
            "openinference.span.kind": "RETRIEVER",
            "input.value": "query string",
            "start_time": "2026-05-20T12:00:00Z",
        }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 1
        # Even the fallback path uses retrieved_context so injection
        # detection sees the right tag.
        assert events[0].provenance_tag == "retrieved_context"
        assert events[0].content == "query string"

    def test_retriever_documents_indexed_correctly(self) -> None:
        # Documents indexed out of order in the source attrs map; the
        # helper sorts by index.
        replayer = PhoenixReplayer()
        span = {
            "span_id": "ret-2",
            "trace_id": "t",
            "openinference.span.kind": "RETRIEVER",
            "start_time": "2026-05-20T12:00:00Z",
            "retrieval.documents.2.document.content": "third doc",
            "retrieval.documents.0.document.content": "first doc",
            "retrieval.documents.1.document.content": "second doc",
        }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        contents = [e.content for e in events]
        assert contents == ["first doc", "second doc", "third doc"]


# ---------------------------------------------------------------------------
# Attribute extraction shapes (flat vs. nested)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAttributeShapes:
    """Phoenix exports may carry attributes inline on the span or nested
    under an ``attributes`` key (the OTel canonical form). Both shapes
    must work."""

    def test_flat_attributes(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        assert len(events) == 3

    def test_otel_nested_attributes(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span_otel_shape()))

        assert len(events) == 3
        # Same content, just different storage shape.
        assert events[1].speaker == "user"
        assert events[1].content == "Say hi."

    def test_camel_case_field_names(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span()
        # Some exporters use camelCase for the trace correlation keys.
        span["traceId"] = span.pop("trace_id")
        span["spanId"] = span.pop("span_id")
        span["startTime"] = span.pop("start_time")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 3


# ---------------------------------------------------------------------------
# Identity propagation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityPropagation:
    def test_session_id_from_session_id_attribute(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span()
        span["session.id"] = "session-from-otel"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.session_id == "session-from-otel" for e in events)

    def test_session_id_falls_back_to_trace_id(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(trace_id="trace-fallback")
        # No session.id on the span.

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.session_id == "trace-fallback" for e in events)

    def test_principal_id_from_user_id_attribute(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span()
        span["user.id"] = "alice"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.principal_id == "alice" for e in events)

    def test_principal_id_default_when_missing(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        assert all(e.principal_id == "unknown-replayed" for e in events)


# ---------------------------------------------------------------------------
# Vendor extras
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestVendorExtras:
    def test_extras_under_namespace(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(span_id="span-extras-1")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        dumped = events[0].model_dump()
        assert dumped["sahajiva.safety_toolkit.phoenix.span_id"] == "span-extras-1"
        assert dumped["sahajiva.safety_toolkit.phoenix.trace_id"] == "trace-001"
        assert dumped["sahajiva.safety_toolkit.phoenix.span_kind"] == "LLM"
        assert dumped["sahajiva.safety_toolkit.phoenix.model"] == "gpt-4o-mini"
        assert dumped["sahajiva.safety_toolkit.phoenix.provider"] == "openai"

    def test_vendor_namespace_override_propagates(self) -> None:
        replayer = PhoenixReplayer(vendor="openinference_generic")
        span = _llm_span(span_id="span-ns-test")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        dumped = events[0].model_dump()
        assert "sahajiva.safety_toolkit.openinference_generic.span_id" in dumped
        assert "sahajiva.safety_toolkit.phoenix.span_id" not in dumped


# ---------------------------------------------------------------------------
# Schema downgrade warnings (criterion #5)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDowngradeWarnings:
    def test_identity_warning_fires_once_per_replay(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay([_llm_span(), _tool_span(), _retriever_span()]))

        identity_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "principal_id / auth_scope / tenant_id" in str(w.message)
        ]
        assert len(identity_warnings) == 1

    def test_token_count_warning(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(
            extras={
                "llm.token_count.prompt": 50,
                "llm.token_count.completion": 100,
                "llm.token_count.total": 150,
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        token_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "llm.token_count" in str(w.message)
        ]
        assert len(token_warnings) == 3

    def test_status_code_warning(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span(extras={"status_code": "ERROR"})

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        status_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "status_code" in str(w.message)
        ]
        assert len(status_warnings) == 1


# ---------------------------------------------------------------------------
# Lazy import contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLazyImportContract:
    def test_dict_path_does_not_import_phoenix(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import sys

        monkeypatch.setitem(sys.modules, "phoenix", None)
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        assert len(events) == 3


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTimestamps:
    def test_iso_string(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        assert events[0].timestamp == datetime(2026, 5, 20, 12, 0, 1, tzinfo=UTC)

    def test_otel_nanoseconds(self) -> None:
        # OTel canonical form uses nanoseconds since epoch as int.
        replayer = PhoenixReplayer()
        span = _llm_span()
        # 2026-05-20 12:00:01 UTC in ns.
        span["start_time"] = 1779278401_000_000_000

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].timestamp.tzinfo is not None
        assert events[0].timestamp.year == 2026

    def test_unparseable_falls_back_to_now(self) -> None:
        replayer = PhoenixReplayer()
        span = _llm_span()
        span["start_time"] = "not-a-timestamp"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].timestamp.tzinfo is not None


# ---------------------------------------------------------------------------
# Realistic JSONL fixture
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRealisticCorpus:
    def test_full_agent_trace(self, tmp_path: Path) -> None:
        # A typical agent trace: chain wrapper containing an LLM span,
        # a tool span (the LLM decided to call a tool), and a final LLM
        # span with the tool result incorporated.
        path = tmp_path / "agent.jsonl"
        spans = [
            _chain_span(span_id="root-chain"),
            _llm_span(
                span_id="llm-1",
                output_messages=[
                    {"role": "assistant", "content": "I need to look up the weather."}
                ],
                start_time="2026-05-20T12:00:01Z",
            ),
            _tool_span(start_time="2026-05-20T12:00:02Z"),
            _llm_span(
                span_id="llm-2",
                input_messages=[
                    {"role": "user", "content": "what's the weather"},
                    {"role": "assistant", "content": "I need to look up the weather."},
                    {"role": "tool", "content": "sunny, 72F"},
                ],
                output_messages=[{"role": "assistant", "content": "It's sunny, 72F."}],
                start_time="2026-05-20T12:00:03Z",
            ),
        ]
        path.write_text(
            "\n".join(json.dumps(s) for s in spans) + "\n",
            encoding="utf-8",
        )
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        # chain (0) + llm-1 (2 inputs + 1 output = 3) + tool (2) + llm-2 (3 inputs + 1 output = 4)
        # = 0 + 3 + 2 + 4 = 9
        assert len(events) == 9

    def test_turn_id_monotone_across_spans(self) -> None:
        replayer = PhoenixReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay([_llm_span(), _tool_span()]))

        turn_ids = [e.turn_id for e in events]
        assert turn_ids == sorted(turn_ids)
        assert len(set(turn_ids)) == len(turn_ids)

    def test_spans_sorted_by_start_time(self) -> None:
        # Author spans out of chronological order; replayer reorders.
        replayer = PhoenixReplayer()
        spans = [
            _llm_span(
                span_id="late",
                input_messages=[{"role": "user", "content": "late"}],
                output_messages=[{"role": "assistant", "content": "late reply"}],
                start_time="2026-05-20T12:00:05Z",
            ),
            _llm_span(
                span_id="early",
                input_messages=[{"role": "user", "content": "early"}],
                output_messages=[{"role": "assistant", "content": "early reply"}],
                start_time="2026-05-20T12:00:01Z",
            ),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(spans))

        agent_events = [e for e in events if e.speaker == "agent"]
        assert agent_events[0].content == "early reply"
        assert agent_events[1].content == "late reply"
