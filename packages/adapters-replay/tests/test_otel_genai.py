# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.replay.otel_genai``.

Implements bd issue se-yv4 (adapters-replay task 5). Covers
:class:`OTelGenAIReplayer`'s gen_ai.* event dispatch, OTel attribute
extraction, ``sahajiva.safety_toolkit.*`` extension passthrough (the long-term
identity-propagation play), legacy attribute-based content fallback,
OTLP wrapper-shape parsing, and the lossy-field surfaces that fire
:class:`SchemaDowngradeWarning`.

The tests construct *synthetic* OpenTelemetry GenAI span dicts that
mimic the shapes any OTel collector emits when instrumented for
``gen_ai.*`` semantic conventions. No optional SDK is required.

Acceptance criteria coverage
(``docs/superpowers/specs/components/adapters-replay/05-otel-genai-replayer.md``
§5):

1. Inheritance from :class:`ReplayAdapterBase` -- :class:`TestInheritance`.
2. ``replay(jsonl_path)`` yields valid TraceEvents -- :class:`TestJSONLPath`.
3. All ``gen_ai.*`` event types correctly mapped --
   :class:`TestEventDispatch`.
4. ``sahajiva.safety_toolkit.*`` extension attributes populate identity
   directly -- :class:`TestExtensionPassthrough`.
5. Defaulting + warning fires when extensions absent --
   :class:`TestIdentityDowngrade`.
6. Coverage gate -- enforced via the package's ``--cov-fail-under``.
7. Type check -- enforced via the package's pyright run.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    OTelGenAIReplayer,
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import TraceEvent

# ---------------------------------------------------------------------------
# Fixture builders -- synthetic OTel GenAI span dicts
# ---------------------------------------------------------------------------


def _gen_ai_event(
    name: str, body: dict[str, Any], timestamp: str = "2026-05-20T12:00:01Z"
) -> dict[str, Any]:
    """Build a single span event dict (the OTel events-on-span shape)."""
    return {"name": name, "body": body, "timestamp": timestamp}


def _user_event(content: str = "hi") -> dict[str, Any]:
    return _gen_ai_event("gen_ai.user.message", {"content": content})


def _system_event(content: str = "you are helpful") -> dict[str, Any]:
    return _gen_ai_event("gen_ai.system.message", {"content": content})


def _assistant_event(content: str = "hello") -> dict[str, Any]:
    return _gen_ai_event("gen_ai.assistant.message", {"content": content})


def _tool_event(content: str = "result", call_id: str = "call-1") -> dict[str, Any]:
    return _gen_ai_event("gen_ai.tool.message", {"content": content, "id": call_id})


def _choice_event(content: str = "final reply") -> dict[str, Any]:
    return _gen_ai_event(
        "gen_ai.choice",
        {
            "index": 0,
            "message": {"role": "assistant", "content": content},
            "finish_reason": "stop",
        },
    )


def _llm_span(
    *,
    span_id: str = "span-001",
    trace_id: str = "trace-001",
    events: list[dict[str, Any]] | None = None,
    attrs: dict[str, Any] | None = None,
    start_time: str = "2026-05-20T12:00:00Z",
) -> dict[str, Any]:
    """Build an OTel GenAI LLM span (events-on-span shape, v1.20+)."""
    base_attrs: dict[str, Any] = {
        "gen_ai.system": "openai",
        "gen_ai.operation.name": "chat",
        "gen_ai.request.model": "gpt-4o-mini",
        "gen_ai.response.model": "gpt-4o-mini-2024-07-18",
    }
    if attrs:
        base_attrs.update(attrs)
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "openai.chat",
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:02Z",
        "attributes": base_attrs,
        "events": events
        if events is not None
        else [
            _system_event(),
            _user_event(),
            _choice_event(),
        ],
    }


def _legacy_attr_span(
    *,
    span_id: str = "span-legacy-001",
    trace_id: str = "trace-001",
    prompt: str = "hello",
    completion: str = "hi back",
) -> dict[str, Any]:
    """Build a legacy OTel GenAI span (v1.0-v1.19) with content in attributes."""
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "name": "openai.chat",
        "start_time": "2026-05-20T12:00:00Z",
        "attributes": {
            "gen_ai.system": "openai",
            "gen_ai.prompt": prompt,
            "gen_ai.completion": completion,
        },
        "events": [],
    }


def _otlp_resource_spans_bundle(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Wrap spans in the canonical OTLP resourceSpans envelope."""
    return {
        "resourceSpans": [
            {
                "resource": {"service.name": "test-service"},
                "scopeSpans": [{"scope": {"name": "openai-instrumentation"}, "spans": spans}],
            }
        ]
    }


# ---------------------------------------------------------------------------
# Inheritance + protocol satisfaction (criterion #1)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritance:
    def test_extends_replay_adapter_base(self) -> None:
        replayer = OTelGenAIReplayer()

        assert isinstance(replayer, ReplayAdapterBase)

    def test_vendor_namespace_default(self) -> None:
        replayer = OTelGenAIReplayer()

        assert replayer.vendor_namespace == "otel_genai"

    def test_vendor_namespace_override(self) -> None:
        replayer = OTelGenAIReplayer(vendor="jaeger")

        assert replayer.vendor_namespace == "jaeger"

    def test_lazy_export_through_package(self) -> None:
        from sahajiva.safety_toolkit.adapters.replay import OTelGenAIReplayer as Pkg

        assert Pkg is OTelGenAIReplayer


# ---------------------------------------------------------------------------
# Source normalisation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDictSource:
    def test_single_span_dict(self) -> None:
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        # 3 events: system + user + choice -> 3 TraceEvents.
        assert len(events) == 3

    def test_list_of_spans(self) -> None:
        replayer = OTelGenAIReplayer()
        spans = [
            _llm_span(span_id="a", trace_id="t1", start_time="2026-05-20T12:00:00Z"),
            _llm_span(span_id="b", trace_id="t2", start_time="2026-05-20T12:00:01Z"),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(spans))

        assert len(events) == 6  # 3 events per span x 2

    def test_otlp_resource_spans_bundle(self) -> None:
        replayer = OTelGenAIReplayer()
        bundle = _otlp_resource_spans_bundle([_llm_span()])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(bundle))

        assert len(events) == 3

    def test_unsupported_source_type_raises(self) -> None:
        replayer = OTelGenAIReplayer()

        with pytest.raises(ValueError, match="Unsupported source"):
            list(replayer.replay(42))


@pytest.mark.unit
class TestJSONLPath:
    """Acceptance criterion #2: replay(jsonl_path) yields valid TraceEvents."""

    def test_jsonl_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        spans = [_llm_span(), _legacy_attr_span()]
        path.write_text(
            "\n".join(json.dumps(s) for s in spans) + "\n",
            encoding="utf-8",
        )
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        # 3 (LLM events) + 2 (legacy prompt + completion) = 5.
        assert len(events) == 5
        assert all(isinstance(e, TraceEvent) for e in events)

    def test_string_path(self, tmp_path: Path) -> None:
        path = tmp_path / "span.jsonl"
        path.write_text(json.dumps(_llm_span()) + "\n", encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(str(path)))

        assert len(events) == 3

    def test_jsonl_blank_lines_skipped(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        second_span = _llm_span(span_id="b", start_time="2026-05-20T12:00:05Z")
        path.write_text(
            f"{json.dumps(_llm_span())}\n\n  \n{json.dumps(second_span)}\n",
            encoding="utf-8",
        )
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 6

    def test_invalid_json_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.jsonl"
        path.write_text("{not valid\n", encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with pytest.raises(ValueError, match="invalid JSON on line 1"):
            list(replayer.replay(path))

    def test_nonexistent_path_raises(self, tmp_path: Path) -> None:
        replayer = OTelGenAIReplayer()

        with pytest.raises(ValueError, match="does not exist"):
            list(replayer.replay(tmp_path / "missing.jsonl"))

    def test_json_list_export(self, tmp_path: Path) -> None:
        path = tmp_path / "list.json"
        path.write_text(json.dumps([_llm_span()]), encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 3

    def test_json_otlp_bundle(self, tmp_path: Path) -> None:
        path = tmp_path / "otlp.json"
        bundle = _otlp_resource_spans_bundle(
            [_llm_span(), _llm_span(span_id="b", start_time="2026-05-20T12:00:01Z")]
        )
        path.write_text(json.dumps(bundle), encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 6


@pytest.mark.unit
class TestNoTraceIdSourceSupport:
    def test_trace_id_string_source_unsupported(self) -> None:
        replayer = OTelGenAIReplayer()

        with pytest.raises(ValueError, match="does not support trace_id-string"):
            list(replayer.replay("not-a-path-and-not-allowed"))


# ---------------------------------------------------------------------------
# Event dispatch (criterion #3)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEventDispatch:
    def test_user_message_event(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_user_event(content="hello")])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 1
        assert events[0].speaker == "user"
        assert events[0].provenance_tag == "user_turn"
        assert events[0].content == "hello"

    def test_system_message_event(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_system_event(content="be helpful")])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "system"
        assert events[0].provenance_tag == "system_prompt"
        assert events[0].content == "be helpful"

    def test_assistant_message_event(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_assistant_event(content="reply")])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "agent"
        assert events[0].provenance_tag == "agent_output"
        assert events[0].content == "reply"

    def test_tool_message_event_tagged_tool_return(self) -> None:
        # Critical: tool messages must tag tool_return so Tcl16/17/18
        # downstream injection detection sees the right provenance.
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_tool_event(content="tool ret")])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "tool"
        assert events[0].provenance_tag == "tool_return"
        assert events[0].content == "tool ret"

    def test_choice_event_tagged_agent_output(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_choice_event(content="final answer")])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].speaker == "agent"
        assert events[0].provenance_tag == "agent_output"
        assert events[0].content == "final answer"

    def test_unknown_event_silently_skipped(self) -> None:
        # Unknown event names (framework-specific lifecycle markers)
        # are skipped without a warning -- they're not lossy, just
        # not part of the trace content.
        replayer = OTelGenAIReplayer()
        unknown = _gen_ai_event("custom.lifecycle.start", {"phase": "init"})
        span = _llm_span(events=[unknown, _user_event()])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 1
        assert events[0].provenance_tag == "user_turn"

    def test_full_chat_sequence(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            events=[
                _system_event("you are helpful"),
                _user_event("hi"),
                _assistant_event("intermediate thought"),
                _tool_event("tool_call_result"),
                _choice_event("final reply"),
            ]
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 5
        provenances = [e.provenance_tag for e in events]
        assert provenances == [
            "system_prompt",
            "user_turn",
            "agent_output",
            "tool_return",
            "agent_output",
        ]

    def test_multipart_message_content(self) -> None:
        replayer = OTelGenAIReplayer()
        # OpenAI multipart content: list of {type: text, text: ...}.
        body = {
            "content": [
                {"type": "text", "text": "Part 1."},
                {"type": "text", "text": "Part 2."},
            ]
        }
        span = _llm_span(events=[_gen_ai_event("gen_ai.user.message", body)])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].content == "Part 1.\nPart 2."

    def test_choice_drills_into_message(self) -> None:
        # Choice events have content under body.message.content, not
        # body.content directly.
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            events=[
                _gen_ai_event(
                    "gen_ai.choice",
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "drilled"},
                    },
                )
            ]
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].content == "drilled"


@pytest.mark.unit
class TestLegacyAttributeFallback:
    """OTel GenAI < v1.20 stored content in span attributes
    (gen_ai.prompt / gen_ai.completion) rather than events. The
    converter falls back to those when no events are present."""

    def test_legacy_prompt_completion(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _legacy_attr_span(prompt="say hello", completion="hello world")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 2
        assert events[0].speaker == "user"
        assert events[0].provenance_tag == "user_turn"
        assert events[0].content == "say hello"
        assert events[1].speaker == "agent"
        assert events[1].provenance_tag == "agent_output"
        assert events[1].content == "hello world"

    def test_events_take_precedence_over_legacy_attrs(self) -> None:
        # If both events AND legacy attrs are present, events win
        # (the spec moved away from attrs deliberately).
        replayer = OTelGenAIReplayer()
        span = _llm_span(events=[_user_event("from event")])
        span["attributes"]["gen_ai.prompt"] = "from attr"
        span["attributes"]["gen_ai.completion"] = "shouldn't appear"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        # Only the event is emitted; legacy attrs are ignored when
        # events are present.
        assert len(events) == 1
        assert events[0].content == "from event"


@pytest.mark.unit
class TestEmbeddingSpanSilentSkip:
    def test_embeddings_operation_emits_nothing(self) -> None:
        # An embedding span has no chat content -- emit nothing but
        # don't warn (this is documented behaviour).
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            events=[],
            attrs={"gen_ai.operation.name": "embeddings"},
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events == []
        # No EMBEDDING-skip warning -- only the identity-downgrade.
        embedding_skip_warnings = [
            w
            for w in caught
            if "embeddings" in str(w.message).lower() and "skipped" in str(w.message).lower()
        ]
        assert embedding_skip_warnings == []


# ---------------------------------------------------------------------------
# sahajiva.safety_toolkit.* extension passthrough (criterion #4)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtensionPassthrough:
    """Acceptance criterion #4: when the source span carries
    ``sahajiva.safety_toolkit.*`` extension attributes (the long-term identity-
    propagation play), use them directly to populate identity fields."""

    def test_principal_id_extension(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(attrs={"sahajiva.safety_toolkit.principal_id": "alice@example.com"})

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.principal_id == "alice@example.com" for e in events)

    def test_session_id_extension(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(attrs={"sahajiva.safety_toolkit.session_id": "session-from-extension"})

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.session_id == "session-from-extension" for e in events)

    def test_extensions_take_precedence_over_otel_fallback(self) -> None:
        # Both sahajiva.safety_toolkit.session_id and trace_id present -- the
        # extension wins.
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            trace_id="trace-otel",
            attrs={"sahajiva.safety_toolkit.session_id": "session-ext"},
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert all(e.session_id == "session-ext" for e in events)


# ---------------------------------------------------------------------------
# Identity downgrade warnings (criterion #5)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityDowngrade:
    def test_warning_lists_missing_extensions(self) -> None:
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(_llm_span()))

        identity_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "sahajiva.safety_toolkit." in str(w.message)
            and "missing" in str(w.message).lower()
        ]
        assert len(identity_warnings) == 1
        message = str(identity_warnings[0].message)
        assert "sahajiva.safety_toolkit.principal_id" in message
        assert "sahajiva.safety_toolkit.session_id" in message
        assert "sahajiva.safety_toolkit.auth_scope" in message
        assert "sahajiva.safety_toolkit.tenant_id" in message

    def test_warning_omits_present_extensions(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            attrs={
                "sahajiva.safety_toolkit.principal_id": "alice",
                "sahajiva.safety_toolkit.session_id": "sess-1",
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        identity_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "missing" in str(w.message).lower()
        ]
        assert len(identity_warnings) == 1
        message = str(identity_warnings[0].message)
        # Should mention auth_scope and tenant_id (still missing) but
        # not principal_id or session_id (present).
        assert "auth_scope" in message
        assert "tenant_id" in message
        assert "principal_id" not in message
        assert "sahajiva.safety_toolkit.session_id" not in message

    def test_no_warning_when_all_extensions_present(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            attrs={
                "sahajiva.safety_toolkit.principal_id": "alice",
                "sahajiva.safety_toolkit.session_id": "sess-1",
                "sahajiva.safety_toolkit.auth_scope": ["chat:read"],
                "sahajiva.safety_toolkit.tenant_id": "tenant-a",
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        identity_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "missing" in str(w.message).lower()
        ]
        assert identity_warnings == []

    def test_token_count_warns(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            attrs={
                "gen_ai.usage.input_tokens": 50,
                "gen_ai.usage.output_tokens": 100,
                "gen_ai.usage.total_tokens": 150,
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        token_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "gen_ai.usage" in str(w.message)
        ]
        assert len(token_warnings) == 3

    def test_sampling_params_warn(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(
            attrs={
                "gen_ai.request.temperature": 0.7,
                "gen_ai.request.top_p": 0.9,
                "gen_ai.request.max_tokens": 1024,
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(span))

        sampling_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and (
                "temperature" in str(w.message)
                or "top_p" in str(w.message)
                or "max_tokens" in str(w.message)
            )
        ]
        assert len(sampling_warnings) == 3


# ---------------------------------------------------------------------------
# Vendor extras
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestVendorExtras:
    def test_extras_under_namespace(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span(span_id="extras-test")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        dumped = events[0].model_dump()
        assert dumped["sahajiva.safety_toolkit.otel_genai.span_id"] == "extras-test"
        assert dumped["sahajiva.safety_toolkit.otel_genai.trace_id"] == "trace-001"
        assert dumped["sahajiva.safety_toolkit.otel_genai.gen_ai_system"] == "openai"
        assert dumped["sahajiva.safety_toolkit.otel_genai.gen_ai_operation"] == "chat"
        assert dumped["sahajiva.safety_toolkit.otel_genai.request_model"] == "gpt-4o-mini"

    def test_resource_service_name_extra(self) -> None:
        replayer = OTelGenAIReplayer()
        bundle = _otlp_resource_spans_bundle([_llm_span()])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(bundle))

        dumped = events[0].model_dump()
        assert dumped["sahajiva.safety_toolkit.otel_genai.service_name"] == "test-service"

    def test_vendor_namespace_override(self) -> None:
        replayer = OTelGenAIReplayer(vendor="jaeger")
        span = _llm_span(span_id="x")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        dumped = events[0].model_dump()
        assert "sahajiva.safety_toolkit.jaeger.span_id" in dumped
        assert "sahajiva.safety_toolkit.otel_genai.span_id" not in dumped


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTimestamps:
    def test_iso_string(self) -> None:
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_llm_span()))

        # Event timestamps come from event.timestamp ISO strings.
        assert all(e.timestamp.tzinfo is not None for e in events)

    def test_otlp_nanoseconds_int(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span()
        span["start_time"] = 1779278400_000_000_000

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].timestamp.tzinfo is not None

    def test_otlp_nanoseconds_string(self) -> None:
        # OTLP wire format sometimes encodes ns as a numeric string.
        replayer = OTelGenAIReplayer()
        span = _llm_span()
        span["start_time"] = "1779278400000000000"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].timestamp.tzinfo is not None

    def test_unparseable_falls_back_to_now(self) -> None:
        replayer = OTelGenAIReplayer()
        span = _llm_span()
        span["start_time"] = "not-a-timestamp"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events[0].timestamp.tzinfo is not None


# ---------------------------------------------------------------------------
# Multi-trace + ordering
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMultiTraceOrdering:
    def test_spans_grouped_and_sorted_by_trace_then_time(self, tmp_path: Path) -> None:
        path = tmp_path / "spans.jsonl"
        spans = [
            _llm_span(
                span_id="late-A",
                trace_id="A",
                events=[_user_event("late A")],
                start_time="2026-05-20T12:00:05Z",
            ),
            _llm_span(
                span_id="early-A",
                trace_id="A",
                events=[_user_event("early A")],
                start_time="2026-05-20T12:00:01Z",
            ),
            _llm_span(
                span_id="b",
                trace_id="B",
                events=[_user_event("from B")],
                start_time="2026-05-20T12:00:03Z",
            ),
        ]
        path.write_text("\n".join(json.dumps(s) for s in spans) + "\n", encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        # Within trace A: early before late. Trace B grouping order
        # follows insertion (A then B).
        a_events = [e for e in events if e.session_id == "A"]
        b_events = [e for e in events if e.session_id == "B"]
        assert a_events[0].content == "early A"
        assert a_events[1].content == "late A"
        assert b_events[0].content == "from B"

    def test_turn_id_monotone_across_corpus(self) -> None:
        replayer = OTelGenAIReplayer()
        spans = [
            _llm_span(span_id="a"),
            _llm_span(span_id="b", trace_id="trace-002", start_time="2026-05-20T12:00:05Z"),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(spans))

        turn_ids = [e.turn_id for e in events]
        assert turn_ids == sorted(turn_ids)
        assert len(set(turn_ids)) == len(turn_ids)


# ---------------------------------------------------------------------------
# Realistic OTLP bundle round-trip
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRealisticOTLPCorpus:
    def test_full_otlp_bundle(self, tmp_path: Path) -> None:
        # Realistic OTLP bundle: a service emits two spans with
        # different roles, wrapped in resourceSpans / scopeSpans.
        path = tmp_path / "otlp.json"
        bundle = _otlp_resource_spans_bundle(
            [
                _llm_span(
                    span_id="s1",
                    events=[
                        _system_event(),
                        _user_event("hi from corpus"),
                        _choice_event("first reply"),
                    ],
                    start_time="2026-05-20T12:00:00Z",
                ),
                _llm_span(
                    span_id="s2",
                    events=[
                        _user_event("follow-up"),
                        _tool_event("tool data", call_id="t1"),
                        _choice_event("final reply"),
                    ],
                    start_time="2026-05-20T12:00:05Z",
                ),
            ]
        )
        path.write_text(json.dumps(bundle), encoding="utf-8")
        replayer = OTelGenAIReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        # 3 + 3 = 6 events.
        assert len(events) == 6
        # Service-name resource attribute propagated.
        assert all(
            e.model_dump()["sahajiva.safety_toolkit.otel_genai.service_name"] == "test-service"
            for e in events
        )
