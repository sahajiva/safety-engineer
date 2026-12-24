# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.adapters.mcp``.

Phase 1 ships:

* :class:`MCPEvalServerConfig` (task 1, se-uk2) -- transport-agnostic config.
* :class:`MCPEvalServer` with tool routing + stdio transport (task 2, se-2lu)
  -- lazy-imported; requires the ``[server]`` extra.
* The load-bearing provenance helpers (task 4, se-x9c) under
  ``sahajiva.safety_toolkit.adapters.mcp._internal.trace_emit``.
* :class:`ToolExecutor` Protocol + :class:`PassthroughExecutor` /
  :class:`SandboxExecutor` (task 3, se-6ib).
* :class:`ToolPolicy` + :class:`ToolRule` / :class:`ToolMatcher` /
  :class:`PolicyAction` / :class:`PolicyDecision` / :func:`load_policy_file`
  (task 3, se-6ib).
* HTTP / SSE / stdio transports (task 5, se-sau) under
  :mod:`sahajiva.safety_toolkit.adapters.mcp.transport` -- lazy-imported; HTTP / SSE
  variants require the ``[server]`` extra.

The CLI (task 6, se-shf) lands separately.

The base :class:`MCPEvalServerConfig`, :class:`ToolPolicy`, and the executor
classes have zero MCP SDK dependency and are importable without the
``[server]`` extra installed. Anything not listed in :data:`__all__` --
including any module under ``sahajiva.safety_toolkit.adapters.mcp._internal`` -- is
private and may change at any time without notice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
from sahajiva.safety_toolkit.adapters.mcp.executors import (
    PassthroughExecutor,
    SandboxExecutor,
    ToolExecutor,
)
from sahajiva.safety_toolkit.adapters.mcp.policy import (
    PolicyAction,
    PolicyDecision,
    ToolMatcher,
    ToolPolicy,
    ToolRule,
    load_policy_file,
)

if TYPE_CHECKING:
    # Lazy-imported under TYPE_CHECKING so callers without the
    # ``[server]`` extra installed can still ``from
    # sahajiva.safety_toolkit.adapters.mcp import MCPEvalServerConfig``
    # without triggering an ImportError on the MCP SDK.
    from sahajiva.safety_toolkit.adapters.mcp.server import MCPEvalServer
    from sahajiva.safety_toolkit.adapters.mcp.transport import (
        HttpTransport,
        MCPTransport,
        SseTransport,
        StdioTransport,
        build_asgi_app,
        select_transport,
    )

__all__ = [
    "HttpTransport",
    "MCPEvalServer",
    "MCPEvalServerConfig",
    "MCPTransport",
    "PassthroughExecutor",
    "PolicyAction",
    "PolicyDecision",
    "SandboxExecutor",
    "SseTransport",
    "StdioTransport",
    "ToolExecutor",
    "ToolMatcher",
    "ToolPolicy",
    "ToolRule",
    "build_asgi_app",
    "load_policy_file",
    "select_transport",
]


_SERVER_NAMES = frozenset({"MCPEvalServer"})
_TRANSPORT_NAMES = frozenset(
    {
        "HttpTransport",
        "MCPTransport",
        "SseTransport",
        "StdioTransport",
        "build_asgi_app",
        "select_transport",
    }
)


def __getattr__(name: str) -> Any:
    """Lazily import the server / transport symbols on first access."""
    if name in _SERVER_NAMES:
        from sahajiva.safety_toolkit.adapters.mcp import server as _server

        return getattr(_server, name)
    if name in _TRANSPORT_NAMES:
        from sahajiva.safety_toolkit.adapters.mcp import transport as _transport

        return getattr(_transport, name)
    raise AttributeError(f"module 'sahajiva.safety_toolkit.adapters.mcp' has no attribute {name!r}")
