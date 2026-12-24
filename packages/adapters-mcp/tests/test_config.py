# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.config``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
adapters-mcp/01-package-scaffold.md`` §5 + the user prompt's per-task
brief):

* AC4 -- ``MCPEvalServerConfig()`` constructs cleanly with defaults.
* AC5 -- env vars prefixed ``SAFETY_TOOLKIT_MCP_`` override the
  declared defaults for every field.
* AC8 -- coverage >=90% on ``config.py`` (the user prompt elevated
  the spec's >=85% target).

Plus the user-prompt's explicit additions:
* every field validator fires on invalid input (rejects unknown
  literal values, out-of-range integers, blank strings, bad lists,
  etc.);
* a ``model_dump()`` -> ``model_validate()`` round-trip preserves the
  config exactly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServerConfig
from sahajiva.safety_toolkit.adapters.mcp.config import ToolExecutorKind, TransportKind
from sahajiva.safety_toolkit.core import ConfigError, load_settings

# ---------------------------------------------------------------------------
# AC4 -- defaults
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDefaults:
    """Bare ``MCPEvalServerConfig()`` populates every field with the spec defaults."""

    def test_construct_with_defaults(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        cfg = MCPEvalServerConfig()
        assert cfg.server_name == "safety-toolkit-mcp-server"
        assert cfg.transport == "stdio"
        assert cfg.host == "127.0.0.1"
        assert cfg.port == 8000
        assert cfg.allowed_origins == []
        assert cfg.max_trace_bytes == 1_048_576
        assert cfg.judge_timeout_ms == 30_000
        assert cfg.policy_file is None
        assert cfg.tool_executor == "sandbox"
        assert cfg.tenant_id is None

    def test_inherits_base_settings_fields(self, isolated_cwd: Path) -> None:
        """The base ``Settings`` fields stay available on the subclass."""
        _ = isolated_cwd
        cfg = MCPEvalServerConfig()
        assert cfg.app_name == "safety-toolkit"
        assert cfg.environment == "dev"
        assert cfg.log_level == "INFO"

    def test_env_prefix_is_mcp_namespaced(self) -> None:
        """The ``SAFETY_TOOLKIT_MCP_`` prefix is the contract for env vars."""
        assert MCPEvalServerConfig.model_config.get("env_prefix") == "SAFETY_TOOLKIT_MCP_"

    def test_load_settings_factory_works(self, isolated_cwd: Path) -> None:
        """The core ``load_settings`` helper also constructs the subclass."""
        _ = isolated_cwd
        cfg = load_settings(MCPEvalServerConfig)
        assert cfg.transport == "stdio"


# ---------------------------------------------------------------------------
# AC5 -- env-var overrides
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEnvVarOverrides:
    """Each field is reachable through its ``SAFETY_TOOLKIT_MCP_*`` env var."""

    def test_server_name_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_SERVER_NAME", "custom-mcp")
        assert MCPEvalServerConfig().server_name == "custom-mcp"

    def test_transport_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_TRANSPORT", "http")
        assert MCPEvalServerConfig().transport == "http"

    def test_host_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_HOST", "0.0.0.0")
        assert MCPEvalServerConfig().host == "0.0.0.0"

    def test_port_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_PORT", "9100")
        assert MCPEvalServerConfig().port == 9100

    def test_allowed_origins_from_env_json(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv(
            "SAFETY_TOOLKIT_MCP_ALLOWED_ORIGINS",
            '["https://app.example.com", "https://admin.example.com"]',
        )
        assert MCPEvalServerConfig().allowed_origins == [
            "https://app.example.com",
            "https://admin.example.com",
        ]

    def test_max_trace_bytes_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_MAX_TRACE_BYTES", "2097152")
        assert MCPEvalServerConfig().max_trace_bytes == 2_097_152

    def test_judge_timeout_ms_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_JUDGE_TIMEOUT_MS", "15000")
        assert MCPEvalServerConfig().judge_timeout_ms == 15_000

    def test_policy_file_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _ = isolated_cwd
        policy_path = tmp_path / "policy.yml"
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_POLICY_FILE", str(policy_path))
        assert MCPEvalServerConfig().policy_file == policy_path

    def test_tool_executor_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_TOOL_EXECUTOR", "passthrough")
        assert MCPEvalServerConfig().tool_executor == "passthrough"

    def test_tenant_id_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_TENANT_ID", "tenant-alpha")
        assert MCPEvalServerConfig().tenant_id == "tenant-alpha"

    def test_case_insensitive_env_var_name(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``case_sensitive=False`` makes lowercase env-var names also work."""
        _ = isolated_cwd
        monkeypatch.setenv("safety_toolkit_mcp_transport", "sse")
        assert MCPEvalServerConfig().transport == "sse"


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
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_PORT", "9999")
        assert MCPEvalServerConfig(port=4242).port == 4242

    def test_load_settings_overrides_win_over_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_TRANSPORT", "http")
        cfg = load_settings(MCPEvalServerConfig, transport="sse")
        assert cfg.transport == "sse"


# ---------------------------------------------------------------------------
# Field validators -- every one fires on invalid input
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFieldValidators:
    """Per the user prompt: every field validator fires on invalid input."""

    @pytest.mark.parametrize("bad", ["websocket", "grpc", "", "STDIO"])
    def test_transport_rejects_unknown_literal(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(transport=bad)  # pyright: ignore[reportArgumentType]

    @pytest.mark.parametrize("bad", ["sandboxed", "real", "", "passthru"])
    def test_tool_executor_rejects_unknown_literal(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(tool_executor=bad)  # pyright: ignore[reportArgumentType]

    @pytest.mark.parametrize("bad", [0, -1, 65536, 70000])
    def test_port_out_of_range(self, isolated_cwd: Path, bad: int) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(port=bad)

    @pytest.mark.parametrize("bad", [0, -1, -1024])
    def test_max_trace_bytes_must_be_positive(self, isolated_cwd: Path, bad: int) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(max_trace_bytes=bad)

    @pytest.mark.parametrize("bad", [0, -1, -500])
    def test_judge_timeout_ms_must_be_positive(self, isolated_cwd: Path, bad: int) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(judge_timeout_ms=bad)

    @pytest.mark.parametrize("bad", ["", "   ", "\t\n"])
    def test_server_name_rejects_blank(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(server_name=bad)

    @pytest.mark.parametrize("bad", ["", "   ", "\t\n"])
    def test_host_rejects_blank(self, isolated_cwd: Path, bad: str) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(host=bad)

    def test_allowed_origins_rejects_blank_entry(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(allowed_origins=["https://app.example.com", ""])

    def test_extra_field_forbidden(self, isolated_cwd: Path) -> None:
        """``extra='forbid'`` catches typo kwargs at construction time."""
        _ = isolated_cwd
        with pytest.raises(ValidationError):
            MCPEvalServerConfig(unknown_field=True)  # pyright: ignore[reportCallIssue]

    def test_load_settings_wraps_validation_error(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An invalid env var surfaces as a structured ``ConfigError``."""
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_TRANSPORT", "grpc")
        with pytest.raises(ConfigError) as exc_info:
            load_settings(MCPEvalServerConfig)
        assert exc_info.value.error_code == "E1008"

    def test_load_settings_rejects_unknown_env_var(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Typos in env-var names are caught by ``load_settings``'s pre-scan."""
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_MCP_NOT_A_FIELD", "x")
        with pytest.raises(ConfigError) as exc_info:
            load_settings(MCPEvalServerConfig)
        assert exc_info.value.error_code == "E1008"


# ---------------------------------------------------------------------------
# Round-trip serialization
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRoundTrip:
    """``model_dump()`` -> ``model_validate()`` preserves the config exactly."""

    def test_default_round_trip(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        original = MCPEvalServerConfig()
        round_tripped = MCPEvalServerConfig.model_validate(original.model_dump())
        assert round_tripped == original

    def test_customized_round_trip(self, isolated_cwd: Path, tmp_path: Path) -> None:
        _ = isolated_cwd
        original = MCPEvalServerConfig(
            server_name="docs-mcp",
            transport="http",
            host="0.0.0.0",
            port=9101,
            allowed_origins=["https://docs.sahajiva.org"],
            max_trace_bytes=512_000,
            judge_timeout_ms=10_000,
            policy_file=tmp_path / "policy.yml",
            tool_executor="passthrough",
            tenant_id="tenant-bravo",
        )
        dumped: dict[str, Any] = original.model_dump()
        round_tripped = MCPEvalServerConfig.model_validate(dumped)
        assert round_tripped == original
        # The dumped dict carries every declared field so downstream YAML
        # consumers see the full surface, not just the mutated ones.
        for field_name in MCPEvalServerConfig.model_fields:
            assert field_name in dumped


# ---------------------------------------------------------------------------
# Re-exports / public-API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicAPI:
    """The package-level ``__init__`` re-exports the scaffold's symbols."""

    def test_config_class_is_re_exported(self) -> None:
        import sahajiva.safety_toolkit.adapters.mcp as mcp_pkg

        assert mcp_pkg.MCPEvalServerConfig is MCPEvalServerConfig
        assert "MCPEvalServerConfig" in mcp_pkg.__all__

    def test_transport_kind_literal_matches_field(self) -> None:
        """``TransportKind`` is the contract; ``transport`` field uses it."""
        # ``Literal`` instances aren't directly introspectable in a stable way
        # so verify by assigning each declared option and round-tripping it
        # through validation.
        expected: tuple[TransportKind, ...] = ("stdio", "http", "sse")
        for value in expected:
            assert MCPEvalServerConfig(transport=value).transport == value

    def test_tool_executor_kind_literal_matches_field(self) -> None:
        expected: tuple[ToolExecutorKind, ...] = ("passthrough", "sandbox")
        for value in expected:
            assert MCPEvalServerConfig(tool_executor=value).tool_executor == value
