# SPDX-License-Identifier: Apache-2.0

"""Typed configuration for the Safety Toolkit docs MCP server.

This module defines :class:`MCPDocsServerConfig` -- the
``pydantic-settings`` model the docs MCP server (``apps/docs-mcp``)
consumes for its bind address, transport, content-root path, and
refresh-webhook settings.

The class extends :class:`sahajiva.safety_toolkit.core.config.Settings` so the
framework-standard ``app_name`` / ``environment`` / ``log_level`` fields
ride alongside the docs-MCP-specific ones. The ``env_prefix`` is
**deliberately distinct** -- ``SAFETY_TOOLKIT_DOCS_MCP_`` -- so this
app's config can coexist in the same process as
:class:`~sahajiva.safety_toolkit.adapters.mcp.MCPEvalServerConfig`
(``SAFETY_TOOLKIT_MCP_``) and :class:`~sahajiva.safety_toolkit.core.Settings`
(``SAFETY_TOOLKIT_``) without env-var collisions.

Per the Safety Toolkit invariants (see ``CLAUDE.md``), configuration
schemas are immutable forward: adding a field with a sane default is
allowed in any release, renaming or repurposing is not.

Example:
    >>> from safety_toolkit_docs_mcp import MCPDocsServerConfig
    >>> cfg = MCPDocsServerConfig()
    >>> cfg.server_name
    'safety-toolkit-docs'
    >>> cfg.transport
    'http'

Env-var override:
    >>> import os
    >>> os.environ["SAFETY_TOOLKIT_DOCS_MCP_TRANSPORT"] = "stdio"
    >>> MCPDocsServerConfig().transport
    'stdio'
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict

from sahajiva.safety_toolkit.core import Settings

__all__ = [
    "MCPDocsServerConfig",
    "TransportKind",
]


TransportKind = Literal["stdio", "http"]
"""Wire transports the docs MCP server understands.

``stdio`` is for local MCP clients spawning the server as a subprocess
(useful for development); ``http`` is the production deployment mode
behind a hosted deployment. The ``sse`` legacy transport is
intentionally not offered by this app -- the docs server is
forward-only and exposes the spec-current StreamableHTTP transport
exclusively. Adapters-mcp itself still supports ``sse`` for clients
that depend on it.
"""


class MCPDocsServerConfig(Settings):
    """Typed configuration for the docs MCP server.

    Extends :class:`sahajiva.safety_toolkit.core.config.Settings` and re-points
    ``env_prefix`` to ``SAFETY_TOOLKIT_DOCS_MCP_`` so docs-MCP env
    vars do not collide with the base settings or the MCP eval-server's
    ``SAFETY_TOOLKIT_MCP_`` namespace.

    Values resolve in this order of precedence (highest first):

    1. Explicit constructor keyword arguments.
    2. Environment variables prefixed ``SAFETY_TOOLKIT_DOCS_MCP_``.
    3. Entries in a ``.env`` file in the current working directory.
    4. The defaults declared below.

    Attributes:
        server_name: Logical name reported to MCP clients. Defaults to
            ``"safety-toolkit-docs"``.
        transport: Wire transport. ``"http"`` (default) for the
            production Fly.io deployment; ``"stdio"`` for local
            dev / MCP-client subprocess mode.
        http_host: Bind address for the ``http`` transport. Defaults to
            ``"0.0.0.0"`` because the only deployment target for this
            app is a Fly.io VM where the loopback default of the
            framework would not accept traffic. Override locally with
            ``127.0.0.1`` if running on a host where exposure is not
            desired.
        http_port: Bind port for the ``http`` transport. Defaults to
            ``8080`` (the standard non-privileged HTTP port the Fly.io
            ``services`` block routes to in our deployment manifest).
            Ignored when ``transport="stdio"``.
        docs_content_root: Filesystem path to the docs content tree the
            server reads at startup + on refresh. Defaults to
            ``../docs-site/src/content/docs`` -- the relative path from
            ``apps/docs-mcp/`` to ``apps/docs-site/src/content/docs/``
            in the monorepo. Production deployments override this to
            point at the directory the build pipeline checks out.
        refresh_webhook_secret: Optional shared secret used by the
            GitHub webhook handler (task 5, se-5dh) to verify the
            ``X-Hub-Signature-256`` header on incoming refresh
            notifications. ``None`` (default) means the webhook is
            disabled and the only refresh path is the periodic poll.
            Wrapped in :class:`pydantic.SecretStr` so the secret is
            never logged via ``repr`` / ``str`` accidentally.
        refresh_interval_seconds: Fallback polling interval, in
            seconds, used when the webhook is unavailable or has not
            fired recently. Defaults to ``3600`` (one hour) per
            ``components/docs-mcp/overview.md`` §10.
    """

    model_config = SettingsConfigDict(
        env_prefix="SAFETY_TOOLKIT_DOCS_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="forbid",
        case_sensitive=False,
    )

    server_name: str = Field(
        default="safety-toolkit-docs",
        min_length=1,
        description="Logical server name reported to MCP clients.",
    )
    transport: TransportKind = Field(
        default="http",
        description="Wire transport: http (production) or stdio (local dev).",
    )
    http_host: str = Field(
        default="0.0.0.0",
        min_length=1,
        description="Bind address for the http transport.",
    )
    http_port: int = Field(
        default=8080,
        ge=1,
        le=65535,
        description="Bind port for the http transport.",
    )
    docs_content_root: Path = Field(
        default=Path("../docs-site/src/content/docs"),
        description="Filesystem path to the docs content tree.",
    )
    refresh_webhook_secret: SecretStr | None = Field(
        default=None,
        description="Shared secret for verifying GitHub refresh-webhook signatures.",
    )
    refresh_interval_seconds: int = Field(
        default=3600,
        ge=1,
        description="Fallback polling interval, in seconds, between refreshes.",
    )

    @field_validator("server_name", "http_host")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        """Reject whitespace-only strings that ``min_length=1`` lets through.

        Pydantic's ``min_length`` constraint counts characters, so the
        single-space string ``" "`` passes ``min_length=1`` despite being
        semantically blank. This validator strips and re-checks so a
        misconfigured deployment fails fast at boundary load time
        rather than producing a server that binds to nothing.
        """
        if not value.strip():
            msg = "must not be blank or whitespace-only"
            raise ValueError(msg)
        return value
