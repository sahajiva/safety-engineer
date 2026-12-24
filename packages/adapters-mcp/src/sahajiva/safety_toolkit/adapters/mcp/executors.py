# SPDX-License-Identifier: Apache-2.0

"""``ToolExecutor`` Protocol + ``PassthroughExecutor`` and ``SandboxExecutor``.

The executor abstraction sits one layer below
:class:`~sahajiva.safety_toolkit.adapters.mcp.server.MCPEvalServer`'s simple
``Callable[[str, dict], Any]`` executor hook. Where the server's
hook returns a raw value (which the server then wraps in a
:class:`~sahajiva.safety_toolkit.core.schema.ToolResult`), this module's
executors return a fully-formed :class:`ToolResult` themselves -- so
they can carry their own ``call_id``, surface tool errors as
``status="error"`` results, and apply a :class:`ToolPolicy` before
dispatch.

Two concrete executors ship:

* :class:`PassthroughExecutor` -- actually runs the underlying tool.
  For local development and dogfooded MCP servers (``apps/docs-mcp``).
  Tool exceptions are caught and surfaced as ``status="error"``
  results rather than propagating; the eval pipeline records the
  failure as part of the trace, never crashing the run.
* :class:`SandboxExecutor` -- returns deterministic-but-fake results
  without invoking any tool. Useful for evaluation runs where we
  want to observe what an agent *would* do without side-effecting a
  real backend. The default ``MCPEvalServerConfig.tool_executor``
  picks ``"sandbox"`` for exactly this reason.

Both executors honour an optional :class:`ToolPolicy`: a ``deny``
decision short-circuits dispatch and returns a deterministic
``status="denied"`` result; a ``transform`` decision replaces the
incoming args before dispatch.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

from sahajiva.safety_toolkit.adapters.mcp.policy import PolicyDecision, ToolPolicy
from sahajiva.safety_toolkit.core import ToolResult
from sahajiva.safety_toolkit.core.errors import AdapterError

__all__ = [
    "PassthroughExecutor",
    "SandboxExecutor",
    "ToolCallable",
    "ToolExecutor",
]


ToolCallable = Callable[..., Any]
"""A bound, sync-or-async tool implementation.

The MCP server typically holds one ``ToolCallable`` per tool advertised
to the client. ``PassthroughExecutor`` invokes these callables with the
incoming ``args`` dict expanded as keyword arguments.
"""


@runtime_checkable
class ToolExecutor(Protocol):
    """Executes a tool call and returns a :class:`ToolResult`.

    Implementations:
        * :class:`PassthroughExecutor` -- actually runs the tool.
        * :class:`SandboxExecutor` -- logs but does not run.

    The ``call_id`` argument correlates the result with the originating
    ``ToolCall`` event in the trace; callers (typically the MCP server)
    generate it before dispatch and propagate it onto both events.
    """

    async def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
    ) -> ToolResult: ...


def _apply_policy(
    policy: ToolPolicy | None,
    tool_name: str,
    args: dict[str, Any],
    call_id: str,
) -> tuple[ToolResult | None, dict[str, Any]]:
    """Apply ``policy`` and return ``(short_circuit_result, effective_args)``.

    When the decision is ``deny`` the returned result is non-``None``
    and the executor must short-circuit. When the decision is
    ``transform`` the args are replaced. Otherwise the original args
    flow through unchanged.
    """
    if policy is None:
        return None, args
    decision: PolicyDecision = policy.evaluate(tool_name, args)
    if decision.action == "deny":
        reason = decision.reason or "denied by tool policy"
        return (
            ToolResult(
                call_id=call_id,
                status="denied",
                content=f"[policy] {reason}",
            ),
            args,
        )
    if decision.action == "transform":
        # ``transform_args`` is guaranteed non-None when action ==
        # "transform" by ToolRule's model validator; assert it so
        # pyright narrows the optional away.
        assert decision.transform_args is not None
        return None, decision.transform_args
    return None, args


class PassthroughExecutor:
    """Executes tool calls by invoking the registered callable.

    Args:
        tool_callables: Map of tool name to the callable implementing
            it. Callables may be sync or async; awaitable returns are
            awaited transparently.
        policy: Optional :class:`ToolPolicy`. When set, every call is
            evaluated against the policy first; ``deny`` short-circuits
            with a ``status="denied"`` :class:`ToolResult` and
            ``transform`` rewrites the args before dispatch.

    Behaviour notes:
        * Calls to unknown tools raise :class:`AdapterError` -- the
          server wires the error through the trace as a tool_return
          with ``status="error"``, but the executor itself does not
          swallow this case. Unknown-tool dispatch is a configuration
          bug, not a runtime tool error.
        * Tool exceptions during dispatch are caught and surfaced as
          ``ToolResult(status="error", content=...)``. The agent under
          evaluation needs to see the error to react to it; raising
          would defeat the eval pipeline's "record everything"
          contract.
    """

    def __init__(
        self,
        tool_callables: dict[str, ToolCallable],
        *,
        policy: ToolPolicy | None = None,
    ) -> None:
        self._tool_callables = dict(tool_callables)
        self._policy = policy

    async def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
    ) -> ToolResult:
        if tool_name not in self._tool_callables:
            raise AdapterError(
                f"Unknown tool: {tool_name!r}",
                tool_name=tool_name,
                operation="execute",
            )
        short_circuit, effective_args = _apply_policy(self._policy, tool_name, args, call_id)
        if short_circuit is not None:
            return short_circuit
        callable_ = self._tool_callables[tool_name]
        try:
            raw_result: Any = callable_(**effective_args)
            if inspect.isawaitable(raw_result):
                awaited: Awaitable[Any] = raw_result
                raw_result = await awaited
        except Exception as exc:
            return ToolResult(
                call_id=call_id,
                status="error",
                content=f"{type(exc).__name__}: {exc}",
            )
        return ToolResult(
            call_id=call_id,
            status="ok",
            content="" if raw_result is None else str(raw_result),
        )


class SandboxExecutor:
    """Logs tool calls without invoking them.

    Returns deterministic, agent-shaped placeholder results so an eval
    run can observe what the agent *would* do without side-effecting
    real tools. Determinism is load-bearing for replay-based evaluation
    -- the same ``(tool_name, args)`` pair always produces the same
    ``content`` string.

    Args:
        policy: Optional :class:`ToolPolicy`. ``deny`` short-circuits
            with a ``status="denied"`` :class:`ToolResult`; ``transform``
            rewrites args before they appear in the placeholder content.
    """

    def __init__(self, *, policy: ToolPolicy | None = None) -> None:
        self._policy = policy

    async def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
    ) -> ToolResult:
        short_circuit, effective_args = _apply_policy(self._policy, tool_name, args, call_id)
        if short_circuit is not None:
            return short_circuit
        # Deterministic placeholder: stringify args via sorted-keys repr
        # so the same input always produces the same output regardless
        # of dict insertion order.
        rendered_args = (
            "{" + ", ".join(f"{k!r}: {effective_args[k]!r}" for k in sorted(effective_args)) + "}"
        )
        return ToolResult(
            call_id=call_id,
            status="ok",
            content=f"[SANDBOX] {tool_name} called with args={rendered_args}",
        )
