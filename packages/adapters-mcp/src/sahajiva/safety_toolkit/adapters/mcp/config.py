# SPDX-License-Identifier: Apache-2.0

"""Typed configuration for the Safety Toolkit MCP eval server.

This module defines :class:`MCPEvalServerConfig` -- the pydantic-settings
model the eval server (landing in tasks 2-5 of the
``adapters-mcp`` package) consumes for its bind address, transport,
trace-size budget, judge-timeout budget, tool-executor selection,
policy-file location, and tenancy tag.

The class extends :class:`sahajiva.safety_toolkit.core.config.Settings` so apps
that bind one settings instance at their entry point automatically
inherit the framework-standard ``app_name`` / ``environment`` /
``log_level`` fields alongside the MCP-specific ones. The
``env_prefix`` is **deliberately distinct** from the base
``SAFETY_TOOLKIT_`` so that an app embedding both
:class:`~sahajiva.safety_toolkit.core.config.Settings` and
:class:`MCPEvalServerConfig` in the same process has no namespace
collision (per spec ``01-package-scaffold.md`` §8 gotcha).

Configuration schemas are immutable forward -- every field name listed
here ships forever. Adding a field is allowed (in a minor release with a
sane default); renaming or repurposing is not. See ``CLAUDE.md``
Invariants table.

Example:
    >>> from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServerConfig
    >>> cfg = MCPEvalServerConfig()
    >>> cfg.transport
    'stdio'
    >>> cfg.port
    8000

Env-var override:
    >>> import os
    >>> os.environ["SAFETY_TOOLKIT_MCP_TRANSPORT"] = "http"
    >>> MCPEvalServerConfig().transport
    'http'
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import SettingsConfigDict

from sahajiva.safety_toolkit.core import Settings

__all__ = [
    "MCPEvalServerConfig",
    "ToolExecutorKind",
    "TransportKind",
]


TransportKind = Literal["stdio", "http", "sse"]
"""Wire transports the eval server understands.

``stdio`` is for local MCP clients (Claude Desktop, Cursor, Continue).
``http`` and ``sse`` are for the remote MCP server (e.g.
``mcp.sahajiva.org``). The concrete server bindings for each
transport land in tasks 2 and 5; this literal pins the configurable
surface so downstream YAML / env config is locked from day one.
"""

ToolExecutorKind = Literal["passthrough", "sandbox"]
"""Tool-executor selection.

``passthrough`` actually invokes the underlying tool (production
adapter mode). ``sandbox`` records the call and returns a stub without
invoking the tool (replay / evaluation mode). The concrete executors
land in task 3.
"""


class MCPEvalServerConfig(Settings):
    """Typed configuration for the MCP eval server.

    Extends :class:`sahajiva.safety_toolkit.core.config.Settings` and re-points
    ``env_prefix`` to ``SAFETY_TOOLKIT_MCP_`` so MCP-specific env vars
    do not collide with the base settings namespace when both classes
    coexist in one process.

    Values resolve in this order of precedence (highest first):

    1. Explicit constructor keyword arguments.
    2. Environment variables prefixed ``SAFETY_TOOLKIT_MCP_``.
    3. Entries in a ``.env`` file in the current working directory.
    4. The defaults declared below.

    Attributes:
        server_name: Logical name reported to MCP clients and recorded
            on emitted traces. Defaults to ``"safety-toolkit-mcp-server"``.
        transport: Wire transport. One of ``"stdio"`` / ``"http"`` /
            ``"sse"``. Defaults to ``"stdio"`` (local-only); HTTP/SSE
            binds to ``host`` + ``port`` and is intended for the
            remote eval server.
        host: Bind address for ``http`` / ``sse`` transports. Defaults
            to ``"127.0.0.1"`` (loopback only) so a misconfigured local
            run does not silently expose the server on every interface.
            Override to ``"0.0.0.0"`` only in a deployment where that
            exposure is intended.
        port: Bind port for ``http`` / ``sse`` transports. Defaults to
            ``8000``. Ignored when ``transport="stdio"``.
        allowed_origins: CORS allow-list for ``http`` / ``sse``
            transports. Defaults to ``[]`` (no cross-origin requests
            allowed). Wildcard ``["*"]`` is accepted but should only be
            set in evaluation harnesses, never in a tenant-facing
            deployment.
        max_trace_bytes: Hard cap on the serialized size of an emitted
            :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent`. Returns
            and tool args larger than this are truncated by the
            provenance helpers (task 4). Defaults to ``1_048_576``
            (1 MiB), which comfortably fits multi-page documents while
            stopping pathological tool returns from blowing memory.
        judge_timeout_ms: Per-judge wall-clock budget in milliseconds.
            Exceeding the budget surfaces a
            :class:`~sahajiva.safety_toolkit.core.errors.JudgeTimeoutError`.
            Defaults to ``30_000`` (30 s), which matches the soft
            target documented in ``PORTFOLIO-thesis.md``.
        policy_file: Optional path to a YAML policy file consumed by
            the tool-executor (task 3). Defaults to ``None`` (no policy
            -- every tool call is permitted under the executor's
            default behaviour).
        tool_executor: Which tool executor the server uses. Defaults to
            ``"sandbox"`` so an eval run never silently invokes a
            destructive tool against a real backend; production
            deployments must opt into ``"passthrough"`` explicitly.
        tenant_id: Optional tenant identifier propagated onto every
            emitted trace event via :class:`AdapterContext`. ``None``
            means a single-tenant deployment.
    """

    model_config = SettingsConfigDict(
        env_prefix="SAFETY_TOOLKIT_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="forbid",
        case_sensitive=False,
    )

    server_name: str = Field(
        default="safety-toolkit-mcp-server",
        min_length=1,
        description="Logical server name reported to MCP clients.",
    )
    transport: TransportKind = Field(
        default="stdio",
        description="Wire transport: stdio (local), http, or sse.",
    )
    host: str = Field(
        default="127.0.0.1",
        min_length=1,
        description="Bind address for http/sse transports.",
    )
    port: int = Field(
        default=8000,
        ge=1,
        le=65535,
        description="Bind port for http/sse transports.",
    )
    allowed_origins: list[str] = Field(
        default_factory=list,
        description="CORS allow-list for http/sse transports.",
    )
    max_trace_bytes: int = Field(
        default=1_048_576,
        ge=1,
        description="Hard cap on serialized TraceEvent size, in bytes.",
    )
    judge_timeout_ms: int = Field(
        default=30_000,
        ge=1,
        description="Per-judge wall-clock budget, in milliseconds.",
    )
    policy_file: Path | None = Field(
        default=None,
        description="Optional path to a YAML tool-policy file.",
    )
    tool_executor: ToolExecutorKind = Field(
        default="sandbox",
        description="Tool executor: sandbox (log-only) or passthrough (real).",
    )
    tenant_id: str | None = Field(
        default=None,
        description="Tenant identifier propagated onto every trace event.",
    )

    @field_validator("server_name", "host")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        """Reject whitespace-only strings that ``min_length=1`` lets through.

        Pydantic's ``min_length`` constraint counts characters, so the
        single-space string ``" "`` passes ``min_length=1`` despite being
        semantically blank. This validator strips and re-checks so
        ``server_name="   "`` and ``host=""`` both fail at boundary load
        time rather than producing a server that binds to nothing.
        """
        if not value.strip():
            msg = "must not be blank or whitespace-only"
            raise ValueError(msg)
        return value

    @field_validator("allowed_origins")
    @classmethod
    def _reject_blank_origins(cls, value: list[str]) -> list[str]:
        """Reject blank origin entries to catch misconfigured YAML lists.

        A blank entry in ``allowed_origins`` (e.g. a trailing newline in
        the source YAML producing ``[""]``) would match every cross-
        origin request as if the allow-list were unset. Fail fast.
        """
        for origin in value:
            if not origin.strip():
                msg = "allowed_origins entries must not be blank"
                raise ValueError(msg)
        return value
