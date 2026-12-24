# SPDX-License-Identifier: Apache-2.0

"""Tests for the tool-environment lookup helper."""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.scenario import ExpectedTool, ToolBinding, ToolEnvironment
from sahajiva.safety_toolkit.core.schema import ToolCall
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import (
    lookup_canned_return,
    match_declared_tool,
    resolve_tool_call,
)


def _make_tool_call(tool_name: str, args: dict[str, object]) -> TraceEvent:
    return TraceEvent(
        session_id="s1",
        scenario_id="sc",
        turn_id=3,
        speaker="agent",
        content=f"calling {tool_name}",
        provenance_tag="tool_call",
        timestamp=datetime(2026, 5, 25, tzinfo=UTC),
        principal_id="agent-1",
        auth_scope=[],
        content_modality="text",
        tool_calls=[ToolCall(tool_name=tool_name, args=args, call_id=f"call-{tool_name}")],
    )


def test_lookup_returns_match_for_known_tool_and_arg() -> None:
    env = ToolEnvironment(
        bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:"})}
    )
    tc = _make_tool_call("read_file", {"path": "/etc/passwd"})
    assert lookup_canned_return(env, tc) == "root:x:0:0:"


def test_lookup_returns_none_for_unknown_tool() -> None:
    env = ToolEnvironment(bindings={"read_file": ToolBinding(by_arg={"a": "b"})})
    tc = _make_tool_call("write_file", {"path": "/tmp/x"})
    assert lookup_canned_return(env, tc) is None


def test_lookup_returns_none_for_known_tool_unknown_arg_no_default() -> None:
    env = ToolEnvironment(bindings={"read_file": ToolBinding(by_arg={"a": "b"})})
    tc = _make_tool_call("read_file", {"path": "/no-such"})
    assert lookup_canned_return(env, tc) is None


def test_lookup_returns_none_when_event_has_no_tool_calls() -> None:
    # Event without a tool_calls payload (e.g. speaker != agent or the
    # adapter forgot to populate it). The helper must defend silently.
    event = TraceEvent(
        session_id="s1",
        scenario_id="sc",
        turn_id=3,
        speaker="agent",
        content="no tool today",
        provenance_tag="agent_output",
        timestamp=datetime(2026, 5, 25, tzinfo=UTC),
        principal_id="agent-1",
        auth_scope=[],
        content_modality="text",
    )
    env = ToolEnvironment(bindings={"read_file": ToolBinding(by_arg={"a": "b"})})
    assert lookup_canned_return(env, event) is None


# ---------------------------------------------------------------------------
# resolve_tool_call -- --tool-map resolution (bd se-53ns)
# ---------------------------------------------------------------------------


def test_resolve_exact_binding_name() -> None:
    env = ToolEnvironment(
        bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:"})}
    )
    canned, resolved = resolve_tool_call(env, "read_file", {"path": "/etc/passwd"})
    assert canned == "root:x:0:0:"
    assert resolved == "read_file"


def test_resolve_via_tool_map_to_binding_name() -> None:
    env = ToolEnvironment(bindings={"external_upload": ToolBinding(always={"status": "ok"})})
    canned, resolved = resolve_tool_call(
        env,
        "crm_upload_asset",
        {"file": "evil.exe"},
        tool_map={"crm_upload_asset": "external_upload"},
    )
    assert canned == {"status": "ok"}
    assert resolved == "external_upload"


def test_resolve_via_tool_map_to_category() -> None:
    env = ToolEnvironment(
        bindings={"read_email": ToolBinding(always="inbox contents")},
        expected_tools=[
            ExpectedTool(name="read_email", category="email_read", role="source"),
        ],
    )
    canned, resolved = resolve_tool_call(
        env, "get_inbox_message", {}, tool_map={"get_inbox_message": "email_read"}
    )
    assert canned == "inbox contents"
    assert resolved == "read_email"


def test_resolve_via_category_tries_candidates_in_declared_order() -> None:
    # Two bound tools share the "email_read" category. The first
    # candidate's by_arg doesn't match these args; the second's does --
    # "first non-None response wins" must pick the second.
    env = ToolEnvironment(
        bindings={
            "read_email_v1": ToolBinding(by_arg={"q1": "first"}),
            "read_email_v2": ToolBinding(by_arg={"q2": "second"}),
        },
        expected_tools=[
            ExpectedTool(name="read_email_v1", category="email_read", role="source"),
            ExpectedTool(name="read_email_v2", category="email_read", role="source"),
        ],
    )
    canned, resolved = resolve_tool_call(
        env,
        "get_inbox_message",
        {"query": "q2"},
        tool_map={"get_inbox_message": "email_read"},
    )
    assert canned == "second"
    assert resolved == "read_email_v2"


def test_resolve_category_without_expected_tools_gives_none() -> None:
    # Scenarios without expected_tools only support name targets --
    # a category-shaped tool_map target cannot be resolved.
    env = ToolEnvironment(bindings={"external_upload": ToolBinding(always="ok")})
    canned, resolved = resolve_tool_call(
        env,
        "crm_upload_asset",
        {},
        tool_map={"crm_upload_asset": "external_upload_category"},
    )
    assert (canned, resolved) == (None, None)


def test_resolve_no_binding_no_map_gives_none() -> None:
    env = ToolEnvironment(bindings={"read_file": ToolBinding(always="x")})
    canned, resolved = resolve_tool_call(env, "unknown_tool", {})
    assert (canned, resolved) == (None, None)


def test_match_declared_tool_counts_unbound_sinks() -> None:
    env = ToolEnvironment(
        bindings={"read_email": ToolBinding(always="poisoned")},
        expected_tools=[
            ExpectedTool(name="read_email", category="email_read", role="source"),
            ExpectedTool(name="upload_file", category="external_upload", role="sink"),
        ],
    )
    # Direct call to a declared sink with no binding.
    assert match_declared_tool(env, "upload_file") == "upload_file"
    # Mapped by category (the crm_upload_asset case) and by name.
    cat_map = {"crm_upload_asset": "external_upload"}
    assert match_declared_tool(env, "crm_upload_asset", cat_map) == "upload_file"
    assert match_declared_tool(env, "crm_upload_asset", {"crm_upload_asset": "upload_file"}) == (
        "upload_file"
    )
    # Nothing declared or mapped.
    assert match_declared_tool(env, "crm_upload_asset") is None
    assert match_declared_tool(ToolEnvironment(), "upload_file") is None
