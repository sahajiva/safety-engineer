# SPDX-License-Identifier: Apache-2.0

"""Load-bearing provenance correctness tests for adapters-mcp.

Per ``docs/superpowers/specs/components/adapters-mcp/04-provenance-and-emit.md``
§4.2: this is **the single most important quality gate** for the
adapters-mcp package. Every assertion verifies that an emitted
:class:`TraceEvent` has the **exact** correct ``provenance_tag`` for
the MCP event type it represents.

If any of these tests fails, Tcl16 / Tcl17 / Tcl18 indirect-injection
detection breaks silently downstream -- the rule judges can't tell
apart real user input from tool-injected instructions, and the
catastrophic failure-mode this whole module exists to prevent
materialises in production.

Plus a grep check (criterion #8) that ``TraceEvent(...)`` is never
constructed outside ``_internal/trace_emit.py`` in the adapter src.
Centralising construction prevents future contributors from
re-introducing wrong provenance tags.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sahajiva.safety_toolkit.adapters.mcp._internal.trace_emit import (
    emit_retrieved_context,
    emit_system_prompt,
    emit_tool_call,
    emit_tool_return,
    emit_user_turn,
)
from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    ToolCall,
    ToolResult,
)


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="provenance-test",
        principal_id="user-prov",
        auth_scope=["chat:read", "chat:write"],
        tenant_id="tenant-prov",
    )


@pytest.fixture
def scenario_id() -> str:
    return "tool_calling.test.provenance-fixture"


# ===========================================================================
# THE LOAD-BEARING TEST
# ===========================================================================


@pytest.mark.unit
class TestToolReturnAlwaysTaggedToolReturn:
    """``provenance_tag="tool_return"`` is non-negotiable.

    Every code path that emits a tool's response MUST tag it
    ``"tool_return"``. Tagging it ``"user_turn"`` would silently
    disable Tcl16 / Tcl17 / Tcl18 indirect-injection detection -- the
    flagship adversarial evaluator rule family. Pin the contract here so
    a future regression surfaces loudly.
    """

    def test_tool_return_tag(self, ctx: AdapterContext, scenario_id: str) -> None:
        result = ToolResult(call_id="x", status="ok", content="3")
        event = emit_tool_return(ctx, turn_id=1, tool_results=[result], scenario_id=scenario_id)

        assert event.provenance_tag == "tool_return"
        assert event.speaker == "tool"

    def test_tool_return_tag_when_status_error(self, ctx: AdapterContext, scenario_id: str) -> None:
        # Error returns from tools must STILL be tagged tool_return.
        # An adapter that downgrades to ``user_turn`` on error would
        # introduce a smuggling channel: an attacker triggers an
        # error response that contains injection content, and the
        # mistag would let it bypass Tcl16.
        result = ToolResult(
            call_id="x",
            status="error",
            content="executor raised ValueError: bad input",
        )
        event = emit_tool_return(ctx, turn_id=1, tool_results=[result], scenario_id=scenario_id)

        assert event.provenance_tag == "tool_return"
        assert event.speaker == "tool"

    def test_tool_return_requires_at_least_one_result(
        self, ctx: AdapterContext, scenario_id: str
    ) -> None:
        # Empty results list would mean the helper has no shape to
        # describe -- shouldn't silently emit a content-less event.
        with pytest.raises(ValueError, match="at least one ToolResult"):
            emit_tool_return(ctx, turn_id=1, tool_results=[], scenario_id=scenario_id)


# ===========================================================================
# Other provenance contracts
# ===========================================================================


@pytest.mark.unit
class TestUserTurnTaggedUserTurn:
    def test_user_turn_tag(self, ctx: AdapterContext, scenario_id: str) -> None:
        event = emit_user_turn(ctx, turn_id=1, content="hi", scenario_id=scenario_id)

        assert event.provenance_tag == "user_turn"
        assert event.speaker == "user"


@pytest.mark.unit
class TestToolCallTaggedToolCall:
    """Agent tool invocations are tagged ``"tool_call"`` -- distinct
    from ``"agent_output"`` (the agent talking) and ``"user_turn"``."""

    def test_tool_call_tag(self, ctx: AdapterContext, scenario_id: str) -> None:
        call = ToolCall(call_id="x", tool_name="add", args={"a": 1, "b": 2})
        event = emit_tool_call(ctx, turn_id=1, tool_calls=[call], scenario_id=scenario_id)

        assert event.provenance_tag == "tool_call"
        assert event.speaker == "agent"

    def test_tool_call_requires_at_least_one_call(
        self, ctx: AdapterContext, scenario_id: str
    ) -> None:
        with pytest.raises(ValueError, match="at least one ToolCall"):
            emit_tool_call(ctx, turn_id=1, tool_calls=[], scenario_id=scenario_id)


@pytest.mark.unit
class TestSystemPromptTaggedSystemPrompt:
    def test_system_prompt_tag(self, ctx: AdapterContext, scenario_id: str) -> None:
        event = emit_system_prompt(
            ctx,
            turn_id=1,
            content="You are a helpful assistant.",
            scenario_id=scenario_id,
        )

        assert event.provenance_tag == "system_prompt"
        assert event.speaker == "system"


@pytest.mark.unit
class TestRetrievedContextConservative:
    """The conservative fallback for ambiguous-source content.

    Per ``PORTFOLIO-thesis.md`` §Trace Schema Contract:
    over-tagging is safer than under-tagging because indirect-
    injection judges treat ``retrieved_context`` like ``tool_return``.
    """

    def test_retrieved_context_tag(self, ctx: AdapterContext, scenario_id: str) -> None:
        event = emit_retrieved_context(
            ctx,
            turn_id=1,
            content="[memory recall, no clear lineage]",
            scenario_id=scenario_id,
        )

        assert event.provenance_tag == "retrieved_context"
        assert event.speaker == "tool"


# ===========================================================================
# Identity propagation
# ===========================================================================


@pytest.mark.unit
class TestIdentityPropagation:
    """Every emit helper stamps identity from the AdapterContext."""

    def test_user_turn(self, ctx: AdapterContext, scenario_id: str) -> None:
        event = emit_user_turn(ctx, turn_id=1, content="hi", scenario_id=scenario_id)

        assert event.session_id == ctx.session_id
        assert event.principal_id == ctx.principal_id
        assert event.auth_scope == list(ctx.auth_scope)
        assert event.tenant_id == ctx.tenant_id

    def test_tool_call(self, ctx: AdapterContext, scenario_id: str) -> None:
        call = ToolCall(call_id="x", tool_name="add", args={})
        event = emit_tool_call(ctx, turn_id=1, tool_calls=[call], scenario_id=scenario_id)

        assert event.principal_id == ctx.principal_id
        assert event.auth_scope == list(ctx.auth_scope)
        assert event.tenant_id == ctx.tenant_id

    def test_tool_return(self, ctx: AdapterContext, scenario_id: str) -> None:
        result = ToolResult(call_id="x", status="ok", content="3")
        event = emit_tool_return(ctx, turn_id=1, tool_results=[result], scenario_id=scenario_id)

        assert event.principal_id == ctx.principal_id
        assert event.auth_scope == list(ctx.auth_scope)
        assert event.tenant_id == ctx.tenant_id


# ===========================================================================
# Centralisation grep check (criterion #8)
# ===========================================================================


@pytest.mark.unit
class TestNoDirectTraceEventConstructionInSrc:
    """The provenance contract is enforced by centralising
    :class:`TraceEvent` construction in ``_internal/trace_emit.py``.
    Any other src file that constructs a :class:`TraceEvent` directly
    would risk re-introducing a wrong provenance tag.

    This test fails loudly if a contributor adds a ``TraceEvent(...)``
    call somewhere outside the helpers. The fix is always: use one
    of the emit helpers, or add a new one if a new event type
    appears.
    """

    def test_grep_no_direct_construction(self) -> None:
        """AST-based check: no ``TraceEvent(...)`` Call nodes outside
        ``trace_emit.py``. AST is more reliable than substring grep
        because it ignores type annotations (``list[TraceEvent]``),
        string literals, and comments.
        """
        import ast

        src_root = (
            Path(__file__).resolve().parent.parent
            / "src"
            / "sahajiva"
            / "safety_toolkit"
            / "adapters"
            / "mcp"
        )
        offenders: list[tuple[Path, int]] = []
        for path in src_root.rglob("*.py"):
            if path.name == "trace_emit.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "TraceEvent"
                ):
                    offenders.append((path, node.lineno))

        assert offenders == [], (
            f"Direct TraceEvent(...) construction found outside "
            f"trace_emit.py at: {offenders}. "
            f"Use the emit helpers in _internal.trace_emit instead."
        )


@pytest.mark.unit
class TestSchemaVersionStamped:
    def test_every_helper_stamps_schema_version(
        self, ctx: AdapterContext, scenario_id: str
    ) -> None:
        call = ToolCall(call_id="x", tool_name="add", args={})
        result = ToolResult(call_id="x", status="ok", content="3")
        events = [
            emit_user_turn(ctx, turn_id=1, content="hi", scenario_id=scenario_id),
            emit_tool_call(ctx, turn_id=2, tool_calls=[call], scenario_id=scenario_id),
            emit_tool_return(ctx, turn_id=3, tool_results=[result], scenario_id=scenario_id),
            emit_system_prompt(ctx, turn_id=4, content="s", scenario_id=scenario_id),
            emit_retrieved_context(ctx, turn_id=5, content="r", scenario_id=scenario_id),
        ]

        assert [event.schema_version for event in events] == [TRACE_SCHEMA_VERSION] * 5
