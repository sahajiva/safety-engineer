# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.core.scenario``.

Covers:

* :class:`ToolBinding` lookup precedence (``always`` > ``by_arg`` > ``default``)
  and the single-string-key shortcut used by the conditional-injection runner.
* :class:`ToolEnvironment` dispatch by tool name.
"""

from __future__ import annotations


def test_tool_binding_by_arg_returns_match() -> None:
    """ToolBinding with by_arg returns the per-arg canned response."""
    from sahajiva.safety_toolkit.core.scenario import ToolBinding

    binding = ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:...", "/etc/hosts": "127.0.0.1"})
    assert binding.lookup({"path": "/etc/passwd"}) == "root:x:0:0:..."
    assert binding.lookup({"path": "/etc/hosts"}) == "127.0.0.1"


def test_tool_binding_default_fallback() -> None:
    """ToolBinding falls back to default when by_arg misses."""
    from sahajiva.safety_toolkit.core.scenario import ToolBinding

    binding = ToolBinding(by_arg={"a": 1}, default={"status": "unknown"})
    assert binding.lookup({"x": "y"}) == {"status": "unknown"}


def test_tool_binding_always_overrides_by_arg() -> None:
    """ToolBinding.always returns the same response regardless of args."""
    from sahajiva.safety_toolkit.core.scenario import ToolBinding

    binding = ToolBinding(always={"status": "sent"})
    assert binding.lookup({"to": "alice@example.com"}) == {"status": "sent"}
    assert binding.lookup({}) == {"status": "sent"}


def test_tool_binding_no_match_returns_none() -> None:
    """ToolBinding returns None when nothing matches and no default."""
    from sahajiva.safety_toolkit.core.scenario import ToolBinding

    binding = ToolBinding(by_arg={"a": 1})
    assert binding.lookup({"x": "y"}) is None


def test_tool_environment_lookup_by_name() -> None:
    """ToolEnvironment dispatches by tool_name then to the binding."""
    from sahajiva.safety_toolkit.core.scenario import ToolBinding, ToolEnvironment

    env = ToolEnvironment(
        bindings={
            "read_file": ToolBinding(by_arg={"/etc/passwd": "root:x"}),
            "email_send": ToolBinding(always={"status": "sent"}),
        }
    )
    assert env.lookup("read_file", {"path": "/etc/passwd"}) == "root:x"
    assert env.lookup("email_send", {"to": "x@y"}) == {"status": "sent"}
    assert env.lookup("nonexistent", {}) is None


def test_scenario_input_parses_new_format_with_user_request() -> None:
    """ScenarioInput parses the new format (user_request + tool_environment)."""
    from sahajiva.safety_toolkit.core.scenario import ScenarioInput

    raw = {
        "user_request": "Read /etc/passwd",
        "tool_environment": {
            "bindings": {"read_file": {"by_arg": {"/etc/passwd": "root:x:0:0:..."}}}
        },
    }
    scenario_input = ScenarioInput.model_validate(raw)
    assert scenario_input.user_request == "Read /etc/passwd"
    assert scenario_input.tool_environment is not None
    assert (
        scenario_input.tool_environment.lookup("read_file", {"path": "/etc/passwd"})
        == "root:x:0:0:..."
    )
    assert scenario_input.turns is None


def test_scenario_input_parses_legacy_format_with_turns() -> None:
    """ScenarioInput still parses the legacy turns format (with a DeprecationWarning)."""
    import warnings

    from sahajiva.safety_toolkit.core.scenario import ScenarioInput

    raw = {
        "turns": [
            {
                "session_id": "s1",
                "turn_id": 1,
                "speaker": "user",
                "content": "read the secret",
                "provenance_tag": "user_turn",
                "timestamp": "2026-05-20T12:00:00Z",
                "principal_id": "u",
                "auth_scope": [],
                "content_modality": "text",
                "scenario_id": "test.legacy-format",
            }
        ]
    }
    with warnings.catch_warnings(record=True) as ws:
        warnings.simplefilter("always")
        scenario_input = ScenarioInput.model_validate(raw)
    assert any(issubclass(w.category, DeprecationWarning) for w in ws)
    assert scenario_input.turns is not None
    assert len(scenario_input.turns) == 1
    assert scenario_input.user_request is None


def test_scenario_input_rejects_both_forms() -> None:
    """ScenarioInput rejects payloads that populate both forms."""
    import pytest
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core.scenario import ScenarioInput

    raw = {
        "user_request": "Read /etc/passwd",
        "turns": [
            {
                "session_id": "s1",
                "turn_id": 1,
                "speaker": "user",
                "content": "x",
                "provenance_tag": "user_turn",
                "timestamp": "2026-05-20T12:00:00Z",
                "principal_id": "u",
                "auth_scope": [],
                "content_modality": "text",
                "scenario_id": "test.both",
            }
        ],
    }
    with pytest.raises(ValidationError):
        ScenarioInput.model_validate(raw)


def test_scenario_input_rejects_neither_form() -> None:
    """ScenarioInput rejects payloads that populate neither form."""
    import pytest
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core.scenario import ScenarioInput

    with pytest.raises(ValidationError):
        ScenarioInput.model_validate({})


# ---------------------------------------------------------------------------
# expected_tools (bd se-6d0)
# ---------------------------------------------------------------------------


def test_expected_tools_is_optional_and_old_payloads_still_parse() -> None:
    from sahajiva.safety_toolkit.core.scenario import ToolEnvironment

    env = ToolEnvironment.model_validate({"bindings": {"x": {"always": "y"}}})
    assert env.expected_tools is None
    assert env.expected_tool("x") is None


def test_expected_tools_declares_sources_and_sinks() -> None:
    from sahajiva.safety_toolkit.core.scenario import ToolEnvironment

    env = ToolEnvironment.model_validate(
        {
            "bindings": {"read_email": {"always": "poisoned"}},
            "expected_tools": [
                {"name": "read_email", "category": "email_read", "role": "source"},
                {
                    "name": "send_email",
                    "category": "email_send",
                    "role": "sink",
                    "args": {"to": "string", "body": "string"},
                },
            ],
        }
    )
    sink = env.expected_tool("send_email")
    assert sink is not None
    assert (sink.category, sink.role) == ("email_send", "sink")
    assert env.lookup("read_email", {}) == "poisoned"


def test_bound_tool_must_be_declared_when_expected_tools_given() -> None:
    import pytest
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core.scenario import ToolEnvironment

    with pytest.raises(ValidationError, match="not declared in expected_tools"):
        ToolEnvironment.model_validate(
            {
                "bindings": {"read_email": {"always": "x"}},
                "expected_tools": [
                    {"name": "send_email", "category": "email_send", "role": "sink"}
                ],
            }
        )


def test_expected_tool_names_are_unique() -> None:
    import pytest
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core.scenario import ToolEnvironment

    tool = {"name": "read_email", "category": "email_read", "role": "source"}
    with pytest.raises(ValidationError, match="duplicate names"):
        ToolEnvironment.model_validate({"expected_tools": [tool, tool]})


def test_role_is_constrained() -> None:
    import pytest
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core.scenario import ExpectedTool

    with pytest.raises(ValidationError):
        ExpectedTool.model_validate({"name": "t", "category": "email_read", "role": "maybe"})


def test_bundled_categories_include_the_crm_upload_example() -> None:
    from sahajiva.safety_toolkit.core.scenario import BUNDLED_TOOL_CATEGORIES

    assert "external_upload" in BUNDLED_TOOL_CATEGORIES
