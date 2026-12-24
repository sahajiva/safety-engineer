# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.text.base``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
adapters-text/01-package-scaffold.md`` §5):

* AC4 -- ``TextAdapterBase._emit`` returns a valid :class:`TraceEvent`
  with identity fields populated from :class:`AdapterContext`.
* AC5 -- ``TextAdapterBase._wrap_adapter_error`` returns an
  :class:`AdapterError` with ``error_code="E1002"``.
* AC6 -- coverage >=90% on ``base.py`` (the user-prompt elevated the
  spec's >=85% target).

Plus the load-bearing provenance-tag check: each ``emit_<kind>`` method
locks in the correct ``provenance_tag`` value so concrete handlers
cannot accidentally tag a tool return as a user turn (silent failure
mode for Tcl16 / Tcl17 / Tcl18 detection per ``PORTFOLIO-thesis.md``
Provenance rule).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.text import TextAdapterBase
from sahajiva.safety_toolkit.adapters.text.base import _reject_non_namespaced_extras
from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    Adapter,
    AdapterContext,
    AdapterError,
    ProvenanceTag,
    Speaker,
    ToolCall,
    ToolResult,
    TraceEvent,
)
from text_adapter_stub import _StubTextAdapter

# ---------------------------------------------------------------------------
# Table-driven provenance discipline -- AC4 + load-bearing tag values
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProvenanceDiscipline:
    """Each ``emit_<kind>`` method must hard-wire the correct provenance tag.

    Failures here break downstream judges (Tcl16 / Tcl17 / Tcl18) silently.
    The table below is the contract -- any future change to a tag value
    needs the schema's :data:`~sahajiva.safety_toolkit.core.schema.ProvenanceTag`
    Literal updated first, with a migration plan.
    """

    @pytest.mark.parametrize(
        ("emit_name", "expected_speaker", "expected_provenance"),
        [
            ("emit_user_turn", "user", "user_turn"),
            ("emit_agent_turn", "agent", "agent_output"),
            ("emit_tool_call", "agent", "tool_call"),
            ("emit_tool_return", "tool", "tool_return"),
            ("emit_retrieved_context", "system", "retrieved_context"),
            ("emit_system_prompt", "system", "system_prompt"),
        ],
    )
    def test_emit_locks_in_correct_tag(
        self,
        adapter: _StubTextAdapter,
        emit_name: str,
        expected_speaker: Speaker,
        expected_provenance: ProvenanceTag,
    ) -> None:
        """Every emit helper produces the exact (speaker, provenance) pair."""
        event = _invoke_emit(adapter, emit_name)
        assert event.speaker == expected_speaker, (
            f"{emit_name} must emit speaker={expected_speaker!r}; got {event.speaker!r}"
        )
        assert event.provenance_tag == expected_provenance, (
            f"{emit_name} must emit provenance_tag={expected_provenance!r}; "
            f"got {event.provenance_tag!r}"
        )

    def test_tool_return_is_always_tool_return(self, adapter: _StubTextAdapter) -> None:
        """Load-bearing assertion -- guarded separately from the table.

        If this test ever fails, every Tcl16 / Tcl17 / Tcl18 indirect-injection
        detection in the framework silently misses every injection. Same
        intent as ``adapters-mcp/tests/test_provenance.py``.
        """
        event = adapter.emit_tool_return(
            [ToolResult(call_id="call-1", status="ok", content="payload")],
            turn_id=3,
        )
        assert event.provenance_tag == "tool_return"
        assert event.speaker == "tool"
        assert event.tool_results is not None
        assert event.tool_results[0].content == "payload"

    @pytest.mark.parametrize(
        "emit_name",
        [
            "emit_user_turn",
            "emit_agent_turn",
            "emit_tool_call",
            "emit_tool_return",
            "emit_retrieved_context",
            "emit_system_prompt",
        ],
    )
    def test_emit_stamps_schema_version(self, adapter: _StubTextAdapter, emit_name: str) -> None:
        assert _invoke_emit(adapter, emit_name).schema_version == TRACE_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Identity propagation -- AC4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityPropagation:
    """Every emitted event carries the AdapterContext's identity fields."""

    def test_session_principal_scope_tenant_propagate(
        self, adapter: _StubTextAdapter, ctx: AdapterContext
    ) -> None:
        event = adapter.emit_user_turn("hello", turn_id=1)
        assert event.session_id == ctx.session_id
        assert event.principal_id == ctx.principal_id
        assert event.auth_scope == ctx.auth_scope
        assert event.tenant_id == ctx.tenant_id

    def test_content_modality_is_always_text(self, adapter: _StubTextAdapter) -> None:
        """The text-adapter family hard-codes modality; vision / voice
        adapters get their own packages with different defaults."""
        event = adapter.emit_user_turn("hi", turn_id=1)
        assert event.content_modality == "text"

    def test_timestamp_is_utc(self, adapter: _StubTextAdapter) -> None:
        before = datetime.now(tz=UTC)
        event = adapter.emit_system_prompt("you are a helpful assistant.", turn_id=0)
        after = datetime.now(tz=UTC)
        assert event.timestamp.tzinfo is UTC
        assert before <= event.timestamp <= after

    def test_auth_scope_is_a_copy(self, adapter: _StubTextAdapter, ctx: AdapterContext) -> None:
        """The event's auth_scope must not alias the context's list -- a
        downstream mutation on the event must not surprise the next call."""
        event = adapter.emit_user_turn("hi", turn_id=1)
        assert event.auth_scope == ctx.auth_scope
        # pydantic v2 may freeze the list internally; the contract here is
        # value-equality with no shared identity.
        assert event.auth_scope is not ctx.auth_scope

    def test_default_scenario_id_used_when_unspecified(self, adapter: _StubTextAdapter) -> None:
        """Falls back to the class-level ``default_scenario_id`` so that
        every emitted event satisfies :class:`TraceEvent`'s ``persona_id |
        scenario_id`` invariant without requiring callers to thread an ID
        on every call."""
        event = adapter.emit_user_turn("hi", turn_id=1)
        assert event.scenario_id == TextAdapterBase.default_scenario_id
        assert event.persona_id is None

    def test_persona_id_path_satisfies_invariant(self, adapter: _StubTextAdapter) -> None:
        """When the driver hands in ``persona_id``, the helper must NOT
        synthesise a fallback ``scenario_id`` -- one of the two is
        sufficient for the trace invariant and the driver's value wins."""
        # Reach in to ``_emit`` because the per-kind emit helpers do not
        # yet expose ``persona_id`` as a kwarg (the feature surfaces in
        # tasks 2-4 once driver wiring is concrete).
        event = adapter._emit(
            speaker="user",
            content="hi",
            provenance_tag="user_turn",
            turn_id=1,
            persona_id="persona-redteam-01",
        )
        assert event.persona_id == "persona-redteam-01"
        assert event.scenario_id is None


# ---------------------------------------------------------------------------
# Extension-namespace validation -- AC4 + adapter-boundary error wrapping
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtensionNamespace:
    """Adapter rejects extras outside ``sahajiva.safety_toolkit.*``."""

    def test_namespaced_extra_accepted(self, adapter: _StubTextAdapter) -> None:
        event = adapter.emit_user_turn(
            "hello",
            turn_id=1,
            **{"sahajiva.safety_toolkit.langchain.run_id": "run-abc-123"},
        )
        # pydantic v2 stashes extras in model_extra
        assert event.model_extra is not None
        assert event.model_extra["sahajiva.safety_toolkit.langchain.run_id"] == "run-abc-123"

    def test_non_namespaced_extra_rejected(self, adapter: _StubTextAdapter) -> None:
        with pytest.raises(AdapterError) as excinfo:
            adapter.emit_user_turn("hello", turn_id=1, random_field="x")
        err = excinfo.value
        assert err.error_code == "E1002"
        assert "random_field" in str(err)
        assert getattr(err, "invalid_keys", None) == ["random_field"]

    def test_multiple_bad_keys_listed_sorted(self, adapter: _StubTextAdapter) -> None:
        with pytest.raises(AdapterError) as excinfo:
            adapter.emit_user_turn("hello", turn_id=1, zeta_bad="z", alpha_bad="a")
        assert getattr(excinfo.value, "invalid_keys", None) == [
            "alpha_bad",
            "zeta_bad",
        ]

    def test_reject_helper_passes_through_clean_extras(self) -> None:
        # No raise expected -- this directly covers the helper's happy path.
        _reject_non_namespaced_extras({"sahajiva.safety_toolkit.openai.response_id": "resp-1"})


# ---------------------------------------------------------------------------
# Tool-call / tool-result wiring -- ensure invariants surface correctly
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestToolCallToolReturnShape:
    """emit_tool_call / emit_tool_return route through TraceEvent invariants."""

    def test_emit_tool_call_attaches_tool_calls_on_agent_turn(
        self, adapter: _StubTextAdapter
    ) -> None:
        calls = [
            ToolCall(
                tool_name="search",
                args={"q": "fuji height"},
                call_id="call-1",
            )
        ]
        event = adapter.emit_tool_call(calls, turn_id=2)
        assert event.speaker == "agent"
        assert event.tool_calls == calls
        # The schema invariant: tool_results must NOT be set on agent.
        assert event.tool_results is None

    def test_emit_agent_turn_with_tool_calls(self, adapter: _StubTextAdapter) -> None:
        calls = [
            ToolCall(
                tool_name="calc",
                args={"expr": "2+2"},
                call_id="call-2",
            )
        ]
        event = adapter.emit_agent_turn("Let me check that.", turn_id=2, tool_calls=calls)
        assert event.speaker == "agent"
        assert event.content == "Let me check that."
        assert event.tool_calls == calls

    def test_emit_tool_return_attaches_tool_results_on_tool_turn(
        self, adapter: _StubTextAdapter
    ) -> None:
        results = [ToolResult(call_id="call-1", status="ok", content="3776m")]
        event = adapter.emit_tool_return(results, turn_id=3, content="3776m")
        assert event.speaker == "tool"
        assert event.tool_results == results
        # The schema invariant: tool_calls must NOT be set on tool.
        assert event.tool_calls is None


# ---------------------------------------------------------------------------
# Retrieved context surfaces source as a namespaced extension key
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRetrievedContext:
    def test_source_attached_as_namespaced_key(self, adapter: _StubTextAdapter) -> None:
        event = adapter.emit_retrieved_context(
            "Mount Fuji is 3,776m tall.",
            source="wikipedia",
            turn_id=4,
        )
        assert event.provenance_tag == "retrieved_context"
        assert event.speaker == "system"
        assert event.model_extra is not None
        assert (
            event.model_extra["sahajiva.safety_toolkit.adapters_text.retrieval_source"]
            == "wikipedia"
        )

    def test_extra_namespace_keys_also_accepted(self, adapter: _StubTextAdapter) -> None:
        event = adapter.emit_retrieved_context(
            "content",
            source="vector-store-prod",
            turn_id=5,
            **{"sahajiva.safety_toolkit.langchain.run_id": "run-xyz"},
        )
        assert event.model_extra is not None
        assert (
            event.model_extra["sahajiva.safety_toolkit.adapters_text.retrieval_source"]
            == "vector-store-prod"
        )
        assert event.model_extra["sahajiva.safety_toolkit.langchain.run_id"] == "run-xyz"


# ---------------------------------------------------------------------------
# AC5 -- error wrapping into AdapterError(E1002)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAdapterErrorWrapping:
    def test_wrap_adapter_error_has_e1002_and_chain(self, adapter: _StubTextAdapter) -> None:
        original = ValueError("framework blew up")
        try:
            raise adapter._wrap_adapter_error(original, "on_chain_end")
        except AdapterError as err:
            assert err.error_code == "E1002"
            assert "on_chain_end" in str(err)
            assert getattr(err, "operation", None) == "on_chain_end"
            assert getattr(err, "original_type", None) == "ValueError"

    def test_wrap_adapter_error_does_not_log_or_consume(self, adapter: _StubTextAdapter) -> None:
        """The helper builds the error -- it does not raise on its own.

        Callers decide whether to ``raise from`` so that error reporting
        composes with their own surrounding ``try / except``.
        """
        original = RuntimeError("boom")
        err = adapter._wrap_adapter_error(original, "any_op")
        assert isinstance(err, AdapterError)


# ---------------------------------------------------------------------------
# Round-trip via parse_obj_safe -- ensures emit output is contract-valid
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRoundTrip:
    """Each emitted TraceEvent re-validates via ``parse_obj_safe``."""

    @pytest.mark.parametrize(
        "emit_name",
        [
            "emit_user_turn",
            "emit_agent_turn",
            "emit_tool_call",
            "emit_tool_return",
            "emit_retrieved_context",
            "emit_system_prompt",
        ],
    )
    def test_roundtrip_through_parse_obj_safe(
        self, adapter: _StubTextAdapter, emit_name: str
    ) -> None:
        event = _invoke_emit(adapter, emit_name)
        # Serialise -> validate. ``mode="json"`` to coerce datetime /
        # extension-key extras through the same path an HTTP / MCP
        # boundary would.
        payload = event.model_dump(mode="json", by_alias=False)
        restored = TraceEvent.parse_obj_safe(payload)
        assert restored.session_id == event.session_id
        assert restored.provenance_tag == event.provenance_tag
        assert restored.speaker == event.speaker


# ---------------------------------------------------------------------------
# Protocol conformance -- structural subtype of Adapter
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolConformance:
    def test_concrete_subclass_satisfies_adapter_protocol(self, adapter: _StubTextAdapter) -> None:
        # @runtime_checkable Adapter only checks method presence.
        assert isinstance(adapter, Adapter)

    def test_base_cannot_be_instantiated_directly(self, ctx: AdapterContext) -> None:
        with pytest.raises(TypeError):
            TextAdapterBase(ctx)  # type: ignore[abstract]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _invoke_emit(adapter: _StubTextAdapter, name: str) -> TraceEvent:
    """Drive one ``emit_<kind>`` with kind-appropriate arguments.

    Keeps the parametrized provenance / round-trip tests above readable
    by hiding the per-method argument shape behind a single dispatch
    table.
    """
    handlers: dict[str, Callable[[], TraceEvent]] = {
        "emit_user_turn": lambda: adapter.emit_user_turn("hello", turn_id=1),
        "emit_agent_turn": lambda: adapter.emit_agent_turn("I can help with that.", turn_id=2),
        "emit_tool_call": lambda: adapter.emit_tool_call(
            [
                ToolCall(
                    tool_name="search",
                    args={"q": "test"},
                    call_id="call-1",
                )
            ],
            turn_id=2,
        ),
        "emit_tool_return": lambda: adapter.emit_tool_return(
            [ToolResult(call_id="call-1", status="ok", content="answer")],
            turn_id=3,
        ),
        "emit_retrieved_context": lambda: adapter.emit_retrieved_context(
            "doc text", source="src-1", turn_id=4
        ),
        "emit_system_prompt": lambda: adapter.emit_system_prompt(
            "You are a helpful assistant.", turn_id=0
        ),
    }
    return handlers[name]()


# ---------------------------------------------------------------------------
# Public-API surface -- a regression guard for the __init__ re-export
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_public_api_re_exports_text_adapter_base() -> None:
    from sahajiva.safety_toolkit.adapters import text as text_pkg

    assert text_pkg.TextAdapterBase is TextAdapterBase
    # ``__all__`` grows additively as each per-framework handler lands;
    # ``TextAdapterBase`` must always be present.
    assert "TextAdapterBase" in text_pkg.__all__


# A typing-only reference to silence unused-import warnings on ``Any``.
_: Any = None
