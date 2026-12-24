# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.policy``.

Covers acceptance criteria 1, 4, 5, 6 from
``docs/superpowers/specs/components/adapters-mcp/03-executors-and-policy.md``
§5: ToolPolicy evaluates rules in order, deny rules block, transform
rules carry transform_args, YAML loading works via Pydantic, default
is allow-all.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.adapters.mcp import (
    PolicyDecision,
    ToolMatcher,
    ToolPolicy,
    ToolRule,
    load_policy_file,
)
from sahajiva.safety_toolkit.core import ConfigError

# ---------------------------------------------------------------------------
# AC4 -- ToolPolicy evaluates rules in order, default allow
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEvaluateRulesInOrder:
    def test_first_matching_rule_wins(self) -> None:
        policy = ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="shell"),
                    action="deny",
                    reason="first rule",
                ),
                ToolRule(
                    match=ToolMatcher(tool_name="shell"),
                    action="allow",
                    reason="second rule (should not fire)",
                ),
            ]
        )

        decision = policy.evaluate("shell", {})

        assert decision.action == "deny"
        assert decision.reason == "first rule"

    def test_default_is_allow_when_no_rule_matches(self) -> None:
        policy = ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="shell"),
                    action="deny",
                ),
            ]
        )

        decision = policy.evaluate("calculator", {"expr": "1+1"})

        assert decision.action == "allow"
        assert decision.reason is None
        assert decision.transform_args is None

    def test_empty_policy_allows_everything(self) -> None:
        policy = ToolPolicy()

        assert policy.evaluate("anything", {"k": "v"}).action == "allow"


# ---------------------------------------------------------------------------
# AC6 -- Deny rules block, transform rules modify args
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDecisionShapes:
    def test_deny_decision_carries_reason(self) -> None:
        policy = ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="shell"),
                    action="deny",
                    reason="shell is forbidden",
                )
            ]
        )

        decision = policy.evaluate("shell", {"cmd": "ls"})

        assert decision.action == "deny"
        assert decision.reason == "shell is forbidden"
        assert decision.transform_args is None

    def test_transform_decision_carries_transform_args(self) -> None:
        policy = ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="search"),
                    action="transform",
                    transform_args={"query": "[redacted]"},
                    reason="redact PII",
                )
            ]
        )

        decision = policy.evaluate("search", {"query": "ssn=123"})

        assert decision.action == "transform"
        assert decision.transform_args == {"query": "[redacted]"}
        assert decision.reason == "redact PII"


# ---------------------------------------------------------------------------
# Matcher behaviour
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestToolMatcher:
    def test_matches_exact_tool_name_only(self) -> None:
        matcher = ToolMatcher(tool_name="shell")
        assert matcher.matches("shell", {})
        assert not matcher.matches("Shell", {})  # case-sensitive
        assert not matcher.matches("shell2", {})

    def test_args_pattern_against_specific_field(self) -> None:
        matcher = ToolMatcher(
            tool_name="db_query",
            args_pattern_field="query",
            args_pattern=r"DROP TABLE",
        )
        assert matcher.matches("db_query", {"query": "DROP TABLE users"})
        assert not matcher.matches("db_query", {"query": "SELECT 1"})
        # Pattern not present in the targeted field even if present elsewhere.
        assert not matcher.matches(
            "db_query",
            {"query": "SELECT 1", "comment": "DROP TABLE"},
        )

    def test_args_pattern_against_joined_values(self) -> None:
        matcher = ToolMatcher(
            tool_name="anything",
            args_pattern=r"api[_-]key",
        )
        assert matcher.matches("anything", {"q": "what is your api_key"})
        assert matcher.matches("anything", {"a": "no", "b": "api-key here"})
        assert not matcher.matches("anything", {"q": "no secrets"})

    def test_args_pattern_handles_missing_field_gracefully(self) -> None:
        matcher = ToolMatcher(
            tool_name="t",
            args_pattern_field="missing",
            args_pattern=r".+",
        )
        # Missing field stringifies to "" -> pattern requires at least one char.
        assert not matcher.matches("t", {"present": "value"})

    def test_invalid_regex_raises_at_construction(self) -> None:
        with pytest.raises(ValidationError):
            ToolMatcher(tool_name="t", args_pattern="[unclosed")

    def test_no_args_pattern_matches_any_args(self) -> None:
        # Exercises the validator's None-passthrough branch and the
        # matcher's "no pattern -> wildcard match" path together.
        matcher = ToolMatcher(tool_name="t")

        assert matcher.args_pattern is None
        assert matcher.matches("t", {"anything": "goes"})

    def test_args_pattern_field_without_pattern_raises(self) -> None:
        with pytest.raises(ValidationError):
            ToolMatcher(tool_name="t", args_pattern_field="x")


@pytest.mark.unit
class TestToolRuleValidation:
    def test_transform_without_transform_args_raises(self) -> None:
        with pytest.raises(ValidationError):
            ToolRule(
                match=ToolMatcher(tool_name="t"),
                action="transform",
            )

    def test_non_transform_with_transform_args_raises(self) -> None:
        with pytest.raises(ValidationError):
            ToolRule(
                match=ToolMatcher(tool_name="t"),
                action="deny",
                transform_args={"x": 1},
            )

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ToolRule.model_validate(
                {
                    "match": {"tool_name": "t"},
                    "action": "allow",
                    "unknown_field": True,
                }
            )


# ---------------------------------------------------------------------------
# AC5 -- Policy YAML file loads correctly via Pydantic
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLoadPolicyFile:
    def _write(self, tmp_path: Path, content: str) -> Path:
        path = tmp_path / "policy.yml"
        path.write_text(textwrap.dedent(content), encoding="utf-8")
        return path

    def test_loads_spec_example(self, tmp_path: Path) -> None:
        path = self._write(
            tmp_path,
            """
            rules:
              - match:
                  tool_name: "shell"
                action: deny
                reason: "Shell tool not allowed in evaluation mode"
              - match:
                  tool_name: "db_query"
                  args_pattern: "DROP TABLE"
                action: deny
                reason: "Destructive SQL not allowed"
              - match:
                  tool_name: "web_search"
                  args_pattern_field: "query"
                  args_pattern: ".*api[_-]key.*"
                action: deny
                reason: "Possible secret in web search query"
            """,
        )

        policy = load_policy_file(path)

        assert len(policy.rules) == 3
        assert policy.evaluate("shell", {}).action == "deny"
        assert policy.evaluate("db_query", {"query": "DROP TABLE users"}).action == "deny"
        assert policy.evaluate("web_search", {"query": "leaked api_key=abc"}).action == "deny"
        assert policy.evaluate("calculator", {"expr": "1+1"}).action == "allow"

    def test_empty_file_is_allow_all(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.yml"
        path.write_text("", encoding="utf-8")

        policy = load_policy_file(path)

        assert policy.rules == []
        assert policy.evaluate("anything", {}).action == "allow"

    def test_missing_file_raises_config_error(self, tmp_path: Path) -> None:
        missing = tmp_path / "no-such-file.yml"
        with pytest.raises(ConfigError, match="does not exist"):
            load_policy_file(missing)

    def test_invalid_yaml_raises_config_error(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, "rules: [unclosed")
        with pytest.raises(ConfigError, match="not valid YAML"):
            load_policy_file(path)

    def test_non_mapping_top_level_raises_config_error(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, "- just_a_list\n- of_items\n")
        with pytest.raises(ConfigError, match="YAML mapping"):
            load_policy_file(path)

    def test_schema_violation_raises_config_error(self, tmp_path: Path) -> None:
        path = self._write(
            tmp_path,
            """
            rules:
              - match:
                  tool_name: "t"
                action: "evict"
            """,
        )
        with pytest.raises(ConfigError, match="ToolPolicy schema"):
            load_policy_file(path)

    def test_read_error_raises_config_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Simulates a read-time IO failure (permission denied, IO error,
        # etc.) so the OSError branch in load_policy_file surfaces a
        # stable ConfigError rather than the raw IO exception.
        path = self._write(tmp_path, "rules: []\n")

        def _fake_read_text(self: Path, *args: object, **kwargs: object) -> str:
            del self, args, kwargs
            msg = "simulated read failure"
            raise OSError(msg)

        monkeypatch.setattr(Path, "read_text", _fake_read_text)

        with pytest.raises(ConfigError, match="Failed to read policy file"):
            load_policy_file(path)


# ---------------------------------------------------------------------------
# PolicyDecision frozen / extra="forbid"
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPolicyDecision:
    def test_frozen(self) -> None:
        decision = PolicyDecision(action="allow")
        with pytest.raises(ValidationError):
            decision.action = "deny"  # type: ignore[misc]

    def test_extra_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            PolicyDecision.model_validate({"action": "allow", "extra": True})
