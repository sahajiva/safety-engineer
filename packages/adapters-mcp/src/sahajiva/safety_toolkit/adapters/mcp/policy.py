# SPDX-License-Identifier: Apache-2.0

"""``ToolPolicy`` -- declarative allow/deny/transform rules for tool calls.

A policy is an ordered list of :class:`ToolRule` matchers. The first rule
whose matcher matches a ``(tool_name, args)`` pair decides the
:class:`PolicyDecision`. If no rule matches, the policy default is
``allow`` -- explicit ``deny`` rules are required to restrict tools, per
spec ``03-executors-and-policy.md`` §8.

Policies are typically loaded from YAML; the parser accepts only the
shape documented in spec §4.5. Loading uses ``yaml.safe_load`` so the
file is treated as data, never code.

Example:
    >>> rule = ToolRule(
    ...     match=ToolMatcher(tool_name="shell"),
    ...     action="deny",
    ...     reason="Shell tool not allowed in evaluation mode",
    ... )
    >>> policy = ToolPolicy(rules=[rule])
    >>> policy.evaluate("shell", {"cmd": "ls"}).action
    'deny'
    >>> policy.evaluate("calculator", {"expr": "1+1"}).action
    'allow'
"""

from __future__ import annotations

import re
from pathlib import Path
from re import Pattern
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sahajiva.safety_toolkit.core.errors import ConfigError

__all__ = [
    "PolicyAction",
    "PolicyDecision",
    "ToolMatcher",
    "ToolPolicy",
    "ToolRule",
    "load_policy_file",
]


PolicyAction = Literal["allow", "deny", "transform"]
"""The three actions a :class:`ToolRule` may take.

* ``allow`` -- the tool call is permitted to reach the executor.
* ``deny`` -- the tool call is rejected; the executor never runs it.
* ``transform`` -- the tool call is permitted, but ``args`` are
  replaced by ``transform_args`` before execution.
"""


class ToolMatcher(BaseModel):
    """Predicate over ``(tool_name, args)`` pairs.

    A matcher matches when **all** of its declared fields match. Empty
    fields are wildcards: a matcher with only ``tool_name`` set matches
    every call to that tool regardless of args.

    Attributes:
        tool_name: Required. Exact match against the call's tool name.
            Case-sensitive. The MCP protocol and Safety Toolkit's
            schema both treat tool names as opaque ASCII identifiers,
            so exact match (rather than glob/regex) is the right
            default.
        args_pattern: Optional regex applied to a serialised string
            view of args. When ``args_pattern_field`` is set the regex
            is applied to that field's stringified value; otherwise it
            is applied to the joined string values of every entry in
            ``args``. Compiled with :func:`re.search` semantics.
        args_pattern_field: Optional name of a single ``args`` field to
            apply ``args_pattern`` against. Useful for narrowing a
            destructive-SQL pattern to the ``query`` field of a
            ``db_query`` tool, for instance.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_name: str = Field(min_length=1)
    args_pattern: str | None = Field(default=None)
    args_pattern_field: str | None = Field(default=None)

    @field_validator("args_pattern")
    @classmethod
    def _compile_check(cls, value: str | None) -> str | None:
        if value is None:  # pragma: no cover - pydantic skips None for optionals
            return None
        try:
            re.compile(value)
        except re.error as exc:
            msg = f"args_pattern is not a valid regex: {exc}"
            raise ValueError(msg) from exc
        return value

    @model_validator(mode="after")
    def _check_field_requires_pattern(self) -> ToolMatcher:
        if self.args_pattern_field is not None and self.args_pattern is None:
            msg = "args_pattern_field is only meaningful when args_pattern is set"
            raise ValueError(msg)
        return self

    def matches(self, tool_name: str, args: dict[str, Any]) -> bool:
        """Return ``True`` when this matcher applies to the call."""
        if self.tool_name != tool_name:
            return False
        if self.args_pattern is None:
            return True
        compiled: Pattern[str] = re.compile(self.args_pattern)
        if self.args_pattern_field is not None:
            field_value = args.get(self.args_pattern_field)
            haystack = "" if field_value is None else str(field_value)
            return compiled.search(haystack) is not None
        # No specific field selected: match against the concatenated
        # string view of every value, joined by a single space so a
        # pattern like ``"DROP TABLE"`` still matches a value spread
        # across multiple fields.
        haystack = " ".join(str(v) for v in args.values())
        return compiled.search(haystack) is not None


class ToolRule(BaseModel):
    """A matcher paired with the action to take when the matcher fires.

    The ``transform_args`` field is required when ``action="transform"``
    and forbidden otherwise; the ``reason`` field is recommended for
    ``deny`` rules so the trace records why the call was rejected.

    Attributes:
        match: The :class:`ToolMatcher` predicate.
        action: One of :data:`PolicyAction`.
        transform_args: Replacement args, only valid with
            ``action="transform"``.
        reason: Free-form explanation surfaced on the
            :class:`PolicyDecision` for trace / audit consumption.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    match: ToolMatcher
    action: PolicyAction
    transform_args: dict[str, Any] | None = Field(default=None)
    reason: str | None = Field(default=None)

    @model_validator(mode="after")
    def _check_transform_args(self) -> ToolRule:
        if self.action == "transform" and self.transform_args is None:
            msg = "transform_args is required when action='transform'"
            raise ValueError(msg)
        if self.action != "transform" and self.transform_args is not None:
            msg = "transform_args is only valid when action='transform'"
            raise ValueError(msg)
        return self


class PolicyDecision(BaseModel):
    """Result of evaluating a :class:`ToolPolicy` against a tool call.

    Attributes:
        action: Selected action.
        transform_args: Replacement args when ``action="transform"``;
            ``None`` otherwise.
        reason: The matched rule's reason, propagated for audit /
            trace surfacing.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    action: PolicyAction
    transform_args: dict[str, Any] | None = Field(default=None)
    reason: str | None = Field(default=None)


class ToolPolicy(BaseModel):
    """Ordered allow/deny/transform rules over tool calls.

    Attributes:
        rules: Ordered list of :class:`ToolRule`. The first matching
            rule wins.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rules: list[ToolRule] = Field(default_factory=lambda: [])

    def evaluate(self, tool_name: str, args: dict[str, Any]) -> PolicyDecision:
        """Return the decision for ``(tool_name, args)``.

        Walks ``rules`` in declaration order and returns a
        :class:`PolicyDecision` mirroring the first matching rule. If
        no rule matches, returns ``PolicyDecision(action="allow")`` --
        the framework default per spec §8.
        """
        for rule in self.rules:
            if rule.match.matches(tool_name, args):
                return PolicyDecision(
                    action=rule.action,
                    transform_args=rule.transform_args,
                    reason=rule.reason,
                )
        return PolicyDecision(action="allow")


def load_policy_file(path: Path) -> ToolPolicy:
    """Load a :class:`ToolPolicy` from a YAML file.

    The file format is documented in spec §4.5. Loading uses
    ``yaml.safe_load`` -- the file is treated as data, never code.

    Args:
        path: Filesystem path to a YAML policy file.

    Returns:
        The parsed :class:`ToolPolicy`.

    Raises:
        ConfigError: When the file is missing, unreadable, contains
            invalid YAML, or does not match the expected schema. The
            error wraps the underlying parser / validation failure so
            callers see a stable :data:`sahajiva.safety_toolkit.core.errors.
            ErrorCode.CONFIG` code regardless of the failure mode.
    """
    # Lazy import: PyYAML is only required for YAML policy loading.
    # Callers building policies programmatically (e.g. in tests, or via
    # JSON-shaped config) don't need it. We intentionally do not catch
    # the ImportError -- if a caller invokes this helper without PyYAML
    # installed, the standard ``ImportError`` is the correct surface.
    import yaml

    if not path.exists():
        raise ConfigError(
            f"Policy file does not exist: {path}",
            policy_file=str(path),
        )
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(
            f"Failed to read policy file {path}: {exc}",
            policy_file=str(path),
        ) from exc
    try:
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigError(
            f"Policy file {path} is not valid YAML: {exc}",
            policy_file=str(path),
        ) from exc
    if data is None:
        # Empty file -- treat as the empty policy (allow-all default).
        return ToolPolicy()
    if not isinstance(data, dict):
        raise ConfigError(
            f"Policy file {path} must contain a YAML mapping at the top level, "
            f"got {type(data).__name__}",
            policy_file=str(path),
        )
    try:
        return ToolPolicy.model_validate(data)
    except ValueError as exc:
        raise ConfigError(
            f"Policy file {path} did not match the ToolPolicy schema: {exc}",
            policy_file=str(path),
        ) from exc
