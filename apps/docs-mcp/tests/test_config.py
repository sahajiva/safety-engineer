# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety_engineer_docs_mcp.config``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
docs-mcp/01-app-scaffold.md`` §5):

* AC2 -- ``MCPDocsServerConfig()`` constructs with defaults.
* AC3 -- env vars override config (``SAFETY_ENGINEER_DOCS_MCP_TRANSPORT=stdio``).
* AC4 -- ``docs_content_root`` resolves to the docs-site content directory.
* AC5 -- skeleton server's constructor raises ``NotImplementedError`` with
  the task-3 marker.
* AC7 -- coverage >=85% on ``config.py`` (the orchestrator brief
  elevated this to >=90%; ``--cov-fail-under=90`` enforces that).

Plus the orchestrator brief's explicit additions:

* Validation failure surfaces as ``ConfigError`` with ``error_code="E1008"``
  via the framework's ``load_settings`` factory.
* Every field validator fires on invalid input.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from safety_engineer.core import ConfigError, load_settings
from safety_engineer_docs_mcp import MCPDocsServer, MCPDocsServerConfig
from safety_engineer_docs_mcp.config import TransportKind

# ---------------------------------------------------------------------------
# AC2 -- defaults
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDefaults:
    """Bare ``MCPDocsServerConfig()`` populates every field with the spec defaults."""

    def test_construct_with_defaults(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        cfg = MCPDocsServerConfig()
        assert cfg.server_name == "safety-engineer-docs"
        assert cfg.transport == "http"
        assert cfg.http_host == "0.0.0.0"
        assert cfg.http_port == 8080
        assert cfg.docs_content_root == Path("../docs-site/src/content/docs")
        assert cfg.refresh_webhook_secret is None
        assert cfg.refresh_interval_seconds == 3600

    def test_inherits_base_settings_fields(self, isolated_cwd: Path) -> None:
        """The base ``Settings`` fields stay available on the subclass."""
        _ = isolated_cwd
        cfg = MCPDocsServerConfig()
        assert cfg.app_name == "safety-engineer"
        assert cfg.environment == "dev"
        assert cfg.log_level == "INFO"

    def test_env_prefix_is_docs_mcp_namespaced(self) -> None:
        """The ``SAFETY_ENGINEER_DOCS_MCP_`` prefix is the contract for env vars."""
        assert MCPDocsServerConfig.model_config.get("env_prefix") == "SAFETY_ENGINEER_DOCS_MCP_"

    def test_load_settings_factory_works(self, isolated_cwd: Path) -> None:
        """The core ``load_settings`` helper also constructs the subclass."""
        _ = isolated_cwd
        cfg = load_settings(MCPDocsServerConfig)
        assert cfg.transport == "http"


# ---------------------------------------------------------------------------
# AC3 -- env-var overrides
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEnvVarOverrides:
    """Each field is reachable through its ``SAFETY_ENGINEER_DOCS_MCP_*`` env var."""

    def test_server_name_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_SERVER_NAME", "custom-docs")
        assert MCPDocsServerConfig().server_name == "custom-docs"

    def test_transport_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_TRANSPORT", "stdio")
        assert MCPDocsServerConfig().transport == "stdio"

    def test_http_host_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST", "127.0.0.1")
        assert MCPDocsServerConfig().http_host == "127.0.0.1"

    def test_http_port_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT", "9090")
        assert MCPDocsServerConfig().http_port == 9090

    def test_docs_content_root_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _ = isolated_cwd
        target = tmp_path / "deployed" / "content" / "docs"
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_DOCS_CONTENT_ROOT", str(target))
        assert MCPDocsServerConfig().docs_content_root == target

    def test_refresh_webhook_secret_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET", "shh")
        secret = MCPDocsServerConfig().refresh_webhook_secret
        assert isinstance(secret, SecretStr)
        assert secret.get_secret_value() == "shh"

    def test_refresh_interval_seconds_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_REFRESH_INTERVAL_SECONDS", "300")
        assert MCPDocsServerConfig().refresh_interval_seconds == 300

    def test_case_insensitive_env_var_name(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``case_sensitive=False`` makes lowercase env-var names also work."""
        _ = isolated_cwd
        monkeypatch.setenv("safety_engineer_docs_mcp_transport", "stdio")
        assert MCPDocsServerConfig().transport == "stdio"


# ---------------------------------------------------------------------------
# Explicit kwargs precedence
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExplicitOverrides:
    """Constructor kwargs win over env vars."""

    def test_constructor_kwargs_win_over_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT", "9999")
        assert MCPDocsServerConfig(http_port=4242).http_port == 4242

    def test_load_settings_overrides_win_over_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_TRANSPORT", "http")
        cfg = load_settings(MCPDocsServerConfig, transport="stdio")
        assert cfg.transport == "stdio"


# ---------------------------------------------------------------------------
# AC4 -- docs_content_root resolves to the docs-site content directory
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDocsContentRootDefault:
    """The default ``docs_content_root`` points at the monorepo docs-site tree."""

    def test_default_is_relative_to_app_dir(self, isolated_cwd: Path) -> None:
        """Default is a *relative* path so the same value works in dev + prod.

        The interpretation is: ``apps/docs-mcp/<this-app>`` -> ``../docs-site/
        src/content/docs/`` resolves to ``apps/docs-site/src/content/docs/``.
        We don't ``.resolve()`` here because that would bake the developer
        machine's absolute path into the schema; the path is resolved at
        the indexer layer (task 2) against whatever cwd the deployment is
        launched from.
        """
        _ = isolated_cwd
        cfg = MCPDocsServerConfig()
        assert cfg.docs_content_root == Path("../docs-site/src/content/docs")
        assert not cfg.docs_content_root.is_absolute()

    def test_default_targets_docs_site_content_dir(self, isolated_cwd: Path) -> None:
        """Joined against ``apps/docs-mcp/`` the default lands on the live tree.

        Concretely this asserts that the same directory the docs-site app
        renders from is what the docs MCP server would index by default.
        """
        _ = isolated_cwd
        cfg = MCPDocsServerConfig()
        repo_root = Path(__file__).resolve().parents[3]
        app_dir = repo_root / "apps" / "docs-mcp"
        resolved = (app_dir / cfg.docs_content_root).resolve()
        expected = (repo_root / "apps" / "docs-site" / "src" / "content" / "docs").resolve()
        assert resolved == expected


# ---------------------------------------------------------------------------
# Field validators -- every one fires on invalid input
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFieldValidators:
    """Per the orchestrator brief: every validator fires on invalid input."""

    @pytest.mark.parametrize("bad", ["sse", "websocket", "grpc", "", "HTTP"])
    def test_transport_rejects_unknown_literal(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(transport=bad)  # pyright: ignore[reportArgumentType]

    @pytest.mark.parametrize("bad", [0, -1, 65536, 70000])
    def test_http_port_out_of_range(self, isolated_cwd: Path, bad: int) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(http_port=bad)

    @pytest.mark.parametrize("bad", [0, -1, -300])
    def test_refresh_interval_seconds_must_be_positive(self, isolated_cwd: Path, bad: int) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(refresh_interval_seconds=bad)

    @pytest.mark.parametrize("bad", ["", "   ", "\t\n"])
    def test_server_name_rejects_blank(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(server_name=bad)

    @pytest.mark.parametrize("bad", ["", "   ", "\t\n"])
    def test_http_host_rejects_blank(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(http_host=bad)

    def test_extra_field_forbidden(self, isolated_cwd: Path) -> None:
        """``extra='forbid'`` catches typo kwargs at construction time."""
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPDocsServerConfig(unknown_field=True)  # pyright: ignore[reportCallIssue]

    def test_load_settings_wraps_validation_error(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An invalid env var surfaces as a structured ``ConfigError`` (E1008)."""
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_TRANSPORT", "grpc")
        with pytest.raises(ConfigError) as exc_info:
            load_settings(MCPDocsServerConfig)
        assert exc_info.value.error_code == "E1008"

    def test_load_settings_rejects_unknown_env_var(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Typos in env-var names are caught by ``load_settings``'s pre-scan."""
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_ENGINEER_DOCS_MCP_NOT_A_FIELD", "x")
        with pytest.raises(ConfigError) as exc_info:
            load_settings(MCPDocsServerConfig)
        assert exc_info.value.error_code == "E1008"


# ---------------------------------------------------------------------------
# Round-trip serialization
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRoundTrip:
    """``model_dump()`` -> ``model_validate()`` preserves the config."""

    def test_default_round_trip(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        original = MCPDocsServerConfig()
        round_tripped = MCPDocsServerConfig.model_validate(original.model_dump())
        assert round_tripped == original

    def test_customized_round_trip(self, isolated_cwd: Path, tmp_path: Path) -> None:
        _ = isolated_cwd
        original = MCPDocsServerConfig(
            server_name="docs-mcp-prod",
            transport="stdio",
            http_host="127.0.0.1",
            http_port=9101,
            docs_content_root=tmp_path / "content",
            refresh_webhook_secret=SecretStr("shh"),
            refresh_interval_seconds=900,
        )
        dumped: dict[str, Any] = original.model_dump()
        round_tripped = MCPDocsServerConfig.model_validate(dumped)
        assert round_tripped == original
        for field_name in MCPDocsServerConfig.model_fields:
            assert field_name in dumped


# ---------------------------------------------------------------------------
# Re-exports / public-API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicAPI:
    """The package-level ``__init__`` re-exports the scaffold's symbols."""

    def test_config_class_is_re_exported(self) -> None:
        import safety_engineer_docs_mcp as docs_mcp_pkg

        assert docs_mcp_pkg.MCPDocsServerConfig is MCPDocsServerConfig
        assert "MCPDocsServerConfig" in docs_mcp_pkg.__all__

    def test_server_class_is_re_exported(self) -> None:
        import safety_engineer_docs_mcp as docs_mcp_pkg

        assert docs_mcp_pkg.MCPDocsServer is MCPDocsServer
        assert "MCPDocsServer" in docs_mcp_pkg.__all__

    def test_transport_kind_literal_matches_field(self) -> None:
        """``TransportKind`` is the contract; ``transport`` field uses it."""
        expected: tuple[TransportKind, ...] = ("stdio", "http")
        for value in expected:
            assert MCPDocsServerConfig(transport=value).transport == value


# ---------------------------------------------------------------------------
# Server class import sanity (real behaviour lives in tests/test_server.py).
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestServerImport:
    """``MCPDocsServer`` is importable from the package root.

    The scaffold-era test that asserted a ``NotImplementedError`` from
    the skeleton constructor was removed when task 3 (``se-wed``)
    replaced the skeleton with the real implementation. End-to-end
    behaviour for the constructor + handlers is exercised in
    ``tests/test_server.py``; this single check is left here so a
    regression in the package-level re-export is caught even when the
    server-suite is not collected.
    """

    def test_class_is_constructible_with_real_indexer(self, tmp_path: Path) -> None:
        from safety_engineer_docs_mcp import ContentIndexer

        cfg = MCPDocsServerConfig(docs_content_root=tmp_path)
        indexer = ContentIndexer(tmp_path)
        indexer.reindex()

        server = MCPDocsServer(cfg, indexer)

        assert server.config is cfg
        assert server.indexer is indexer
