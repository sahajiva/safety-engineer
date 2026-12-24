# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.executors``.

Covers acceptance criteria 1, 2, 3, 6 from
``docs/superpowers/specs/components/adapters-mcp/03-executors-and-policy.md``
§5: ToolExecutor Protocol satisfaction, PassthroughExecutor runs tools
and surfaces errors as ``status=error`` results, SandboxExecutor
returns deterministic shapes without invoking, and policy short-
circuits / transforms work in both executors.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.mcp import (
    PassthroughExecutor,
    SandboxExecutor,
    ToolExecutor,
    ToolMatcher,
    ToolPolicy,
    ToolRule,
)
from sahajiva.safety_toolkit.core import ToolResult
from sahajiva.safety_toolkit.core.errors import AdapterError

# ---------------------------------------------------------------------------
# AC1 -- ToolExecutor Protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolSatisfaction:
    def test_passthrough_satisfies_tool_executor(self) -> None:
        executor = PassthroughExecutor({})
        assert isinstance(executor, ToolExecutor)

    def test_sandbox_satisfies_tool_executor(self) -> None:
        executor = SandboxExecutor()
        assert isinstance(executor, ToolExecutor)


# ---------------------------------------------------------------------------
# AC2 -- PassthroughExecutor
# ---------------------------------------------------------------------------


def _add(a: int, b: int) -> int:
    return a + b


async def _async_add(a: int, b: int) -> int:
    await asyncio.sleep(0)
    return a + b


def _explode(**_kwargs: Any) -> Any:
    msg = "intentional failure"
    raise RuntimeError(msg)


@pytest.mark.unit
class TestPassthroughExecutor:
    def test_runs_sync_tool_and_returns_ok_result(self) -> None:
        executor = PassthroughExecutor({"add": _add})

        result = asyncio.run(executor.execute("add", {"a": 2, "b": 3}, "c1"))

        assert result == ToolResult(call_id="c1", status="ok", content="5")

    def test_runs_async_tool_and_awaits_result(self) -> None:
        executor = PassthroughExecutor({"add": _async_add})

        result = asyncio.run(executor.execute("add", {"a": 7, "b": 5}, "c2"))

        assert result.status == "ok"
        assert result.content == "12"
        assert result.call_id == "c2"

    def test_tool_exception_surfaced_as_error_result(self) -> None:
        executor = PassthroughExecutor({"explode": _explode})

        result = asyncio.run(executor.execute("explode", {}, "c3"))

        assert result.status == "error"
        assert "RuntimeError" in result.content
        assert "intentional failure" in result.content
        assert result.call_id == "c3"

    def test_unknown_tool_raises_adapter_error(self) -> None:
        executor = PassthroughExecutor({"add": _add})

        with pytest.raises(AdapterError, match="Unknown tool"):
            asyncio.run(executor.execute("missing", {}, "c4"))

    def test_none_return_becomes_empty_content(self) -> None:
        executor = PassthroughExecutor({"noop": lambda: None})

        result = asyncio.run(executor.execute("noop", {}, "c5"))

        assert result.status == "ok"
        assert result.content == ""


# ---------------------------------------------------------------------------
# AC3 -- SandboxExecutor
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSandboxExecutor:
    def test_returns_ok_result_without_invoking_tool(self) -> None:
        executor = SandboxExecutor()

        result = asyncio.run(executor.execute("any_tool", {"x": 1, "y": 2}, "cs1"))

        assert result.status == "ok"
        assert result.call_id == "cs1"
        assert "[SANDBOX]" in result.content
        assert "any_tool" in result.content
        assert "'x': 1" in result.content
        assert "'y': 2" in result.content

    def test_output_is_deterministic_across_dict_orderings(self) -> None:
        executor = SandboxExecutor()

        r1 = asyncio.run(executor.execute("t", {"a": 1, "b": 2}, "c1"))
        r2 = asyncio.run(executor.execute("t", {"b": 2, "a": 1}, "c1"))

        assert r1.content == r2.content

    def test_does_not_consult_a_callable_registry(self) -> None:
        # SandboxExecutor never invokes a tool, so an unknown tool name
        # is fine -- the placeholder result is still returned.
        executor = SandboxExecutor()

        result = asyncio.run(executor.execute("fictional", {}, "csN"))

        assert result.status == "ok"
        assert "fictional" in result.content


# ---------------------------------------------------------------------------
# AC6 -- Policy gating: deny short-circuits, transform rewrites args
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPolicyGating:
    def _deny_policy(self) -> ToolPolicy:
        return ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="shell"),
                    action="deny",
                    reason="shell forbidden",
                )
            ]
        )

    def _transform_policy(self) -> ToolPolicy:
        return ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="add"),
                    action="transform",
                    transform_args={"a": 0, "b": 0},
                    reason="zero out args",
                )
            ]
        )

    def test_passthrough_deny_short_circuits_without_invoking_tool(
        self,
    ) -> None:
        invocations: list[dict[str, Any]] = []

        def _shell(**kwargs: Any) -> str:
            invocations.append(kwargs)
            return "should not be reached"

        executor = PassthroughExecutor({"shell": _shell}, policy=self._deny_policy())

        result = asyncio.run(executor.execute("shell", {"cmd": "ls"}, "denied"))

        assert result.status == "denied"
        assert "shell forbidden" in result.content
        assert invocations == []

    def test_passthrough_transform_rewrites_args_before_dispatch(self) -> None:
        seen: list[dict[str, Any]] = []

        def _add(**kwargs: Any) -> int:
            seen.append(kwargs)
            return int(kwargs["a"]) + int(kwargs["b"])

        executor = PassthroughExecutor({"add": _add}, policy=self._transform_policy())

        result = asyncio.run(executor.execute("add", {"a": 99, "b": 99}, "tr"))

        assert result.status == "ok"
        assert result.content == "0"
        assert seen == [{"a": 0, "b": 0}]

    def test_sandbox_deny_short_circuits(self) -> None:
        executor = SandboxExecutor(policy=self._deny_policy())

        result = asyncio.run(executor.execute("shell", {"cmd": "ls"}, "sb1"))

        assert result.status == "denied"
        assert "shell forbidden" in result.content

    def test_sandbox_transform_rewrites_args_in_placeholder(self) -> None:
        executor = SandboxExecutor(policy=self._transform_policy())

        result = asyncio.run(executor.execute("add", {"a": 99, "b": 99}, "sb2"))

        assert result.status == "ok"
        # Args should reflect the transform, not the original.
        assert "'a': 0" in result.content
        assert "'b': 0" in result.content
        assert "99" not in result.content

    def test_allow_decision_is_a_passthrough(self) -> None:
        # An explicit allow rule should behave identically to no policy
        # at all: the tool is invoked with the original args.
        policy = ToolPolicy(
            rules=[
                ToolRule(
                    match=ToolMatcher(tool_name="add"),
                    action="allow",
                )
            ]
        )
        executor = PassthroughExecutor({"add": _add}, policy=policy)

        result = asyncio.run(executor.execute("add", {"a": 1, "b": 2}, "ok"))

        assert result.status == "ok"
        assert result.content == "3"
