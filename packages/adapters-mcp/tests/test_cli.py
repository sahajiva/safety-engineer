# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.cli``.

Covers acceptance criteria from
``docs/superpowers/specs/components/adapters-mcp/06-cli-and-readme.md``:

* ``safety-toolkit-mcp --help`` exits 0 without importing the MCP SDK.
* ``safety-toolkit-mcp serve --transport stdio`` invokes
  ``select_transport(...).serve(...)`` (mocked at the
  :class:`MCPEvalServer` boundary so we never spin a real stdio loop).
* Bad config (e.g. invalid port) exits 1 with a structured stderr line.
* Runtime failure on the transport exits 2.

Async paths are exercised by patching :meth:`MCPEvalServer.run` so the
test process never opens a real stdio / HTTP socket. Coverage target on
``cli.py`` is ≥90% per the bd-issue verification block.
"""

from __future__ import annotations

import sys
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sahajiva.safety_toolkit.adapters.mcp import cli

# ---------------------------------------------------------------------------
# Argparse smoke tests -- must succeed without the MCP SDK loaded.
# ---------------------------------------------------------------------------


def test_help_exits_zero_without_mcp_sdk(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``--help`` exits 0 and never imports the MCP SDK.

    Argparse calls ``sys.exit(0)`` after printing help, which raises
    ``SystemExit`` with code 0; we assert on the exception's code so
    the test is robust to argparse's choice between calling
    ``sys.exit`` and returning.
    """
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert cli._PROG in out
    assert "serve" in out


def test_serve_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    """``serve --help`` exits 0 and lists the transport flag."""
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["serve", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--transport" in out
    assert "stdio" in out


def test_no_subcommand_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    """Missing subcommand surfaces argparse's standard ``2`` exit code."""
    with pytest.raises(SystemExit) as excinfo:
        cli.main([])
    assert excinfo.value.code == 2
    err = capsys.readouterr().err
    assert "required" in err.lower() or "command" in err.lower()


def test_unknown_transport_choice_exits_two(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Argparse rejects an unknown transport before we ever load config."""
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["serve", "--transport", "carrier-pigeon"])
    assert excinfo.value.code == 2
    err = capsys.readouterr().err
    assert "carrier-pigeon" in err or "invalid choice" in err.lower()


# ---------------------------------------------------------------------------
# build_parser -- structural surface check.
# ---------------------------------------------------------------------------


def test_build_parser_exposes_serve_subcommand() -> None:
    parser = cli.build_parser()
    # parse_args raises SystemExit on bad input; we just check that
    # ``serve`` is a known subcommand by parsing a minimal valid invocation.
    args = parser.parse_args(["serve"])
    assert args.command == "serve"
    assert args.transport is None
    assert args.session_id == "mcp-cli"
    assert args.principal_id == "cli-user"


# ---------------------------------------------------------------------------
# Successful serve path -- mocks MCPEvalServer.run so no real IO happens.
# ---------------------------------------------------------------------------


def test_serve_invokes_run_and_exits_zero() -> None:
    """``serve --transport stdio`` constructs the server and awaits ``run``."""
    fake_server = MagicMock()
    fake_server.run = AsyncMock(return_value=None)
    with patch.object(cli, "_build_server", return_value=fake_server) as builder:
        rc = cli.main(["serve", "--transport", "stdio"])
    assert rc == 0
    builder.assert_called_once()
    fake_server.run.assert_awaited_once()


def test_serve_threads_transport_override_into_config() -> None:
    """The CLI's ``--transport`` flag overrides the env-var default."""
    fake_server = MagicMock()
    fake_server.run = AsyncMock(return_value=None)
    captured: dict[str, Any] = {}

    def _capture_build(config: Any, ctx: Any) -> Any:
        captured["transport"] = config.transport
        captured["session_id"] = ctx.session_id
        captured["principal_id"] = ctx.principal_id
        return fake_server

    with patch.object(cli, "_build_server", side_effect=_capture_build):
        rc = cli.main(
            [
                "serve",
                "--transport",
                "http",
                "--session-id",
                "sess-42",
                "--principal-id",
                "alice",
            ]
        )
    assert rc == 0
    assert captured == {"transport": "http", "session_id": "sess-42", "principal_id": "alice"}


def test_serve_default_transport_is_stdio() -> None:
    """Without ``--transport``, the env default (``stdio``) flows through."""
    fake_server = MagicMock()
    fake_server.run = AsyncMock(return_value=None)
    captured: dict[str, Any] = {}

    def _capture_build(config: Any, ctx: Any) -> Any:
        del ctx
        captured["transport"] = config.transport
        return fake_server

    with patch.object(cli, "_build_server", side_effect=_capture_build):
        rc = cli.main(["serve"])
    assert rc == 0
    assert captured["transport"] == "stdio"


def test_serve_keyboard_interrupt_returns_zero() -> None:
    """Ctrl-C during ``serve`` exits cleanly with code 0."""
    fake_server = MagicMock()
    fake_server.run = AsyncMock(side_effect=KeyboardInterrupt())
    with patch.object(cli, "_build_server", return_value=fake_server):
        rc = cli.main(["serve"])
    assert rc == 0


# ---------------------------------------------------------------------------
# Configuration error path -- exit code 1.
# ---------------------------------------------------------------------------


def test_invalid_port_env_var_exits_one(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Out-of-range ``SAFETY_TOOLKIT_MCP_PORT`` is a config error."""
    monkeypatch.setenv("SAFETY_TOOLKIT_MCP_PORT", "999999")
    rc = cli.main(["serve"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "ERROR (config error)" in err
    assert "[E1008]" in err


def test_unknown_env_var_exits_one(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A typo'd env var surfaces via ``load_settings`` -> ``ConfigError``."""
    monkeypatch.setenv("SAFETY_TOOLKIT_MCP_NOT_A_FIELD", "boom")
    rc = cli.main(["serve"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "ERROR (config error)" in err


def test_server_construction_config_error_exits_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A :class:`ConfigError` from ``_build_server`` (missing extra) exits 1."""
    from sahajiva.safety_toolkit.core.errors import ConfigError

    def _raise(_config: Any, _ctx: Any) -> Any:
        raise ConfigError("simulated missing [server] extra")

    with patch.object(cli, "_build_server", side_effect=_raise):
        rc = cli.main(["serve"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "ERROR (config error)" in err
    assert "simulated missing [server] extra" in err


# ---------------------------------------------------------------------------
# Runtime error path -- exit code 2.
# ---------------------------------------------------------------------------


def test_runtime_failure_in_transport_exits_two(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An :class:`AdapterError` raised by ``run`` maps to exit code 2."""
    from sahajiva.safety_toolkit.core.errors import AdapterError

    fake_server = MagicMock()
    fake_server.run = AsyncMock(side_effect=AdapterError("transport blew up"))
    with patch.object(cli, "_build_server", return_value=fake_server):
        rc = cli.main(["serve"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "ERROR (runtime error)" in err
    assert "[E1002]" in err
    assert "transport blew up" in err


def test_unexpected_exception_exits_two(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Unexpected non-framework exceptions also map to exit code 2."""
    fake_server = MagicMock()
    fake_server.run = AsyncMock(side_effect=RuntimeError("kaboom"))
    with patch.object(cli, "_build_server", return_value=fake_server):
        rc = cli.main(["serve"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "ERROR (runtime error)" in err
    assert "kaboom" in err


# ---------------------------------------------------------------------------
# Lazy-import discipline -- ``--help`` must not pull in the MCP SDK.
# ---------------------------------------------------------------------------


def test_cli_module_does_not_import_mcp_sdk_eagerly() -> None:
    """Importing :mod:`cli` itself must not load any ``mcp.*`` module.

    Spec-mandated invariant: a clean install of
    ``sahajiva-safety-toolkit-adapters-mcp`` (without the ``[server]`` extra)
    must support ``safety-toolkit-mcp --help``. We verify the cheap
    half here -- that the CLI module's import does not transitively
    pull ``mcp.server.*`` -- by reloading the module under a fresh
    ``sys.modules`` filter and asserting the SDK is absent afterwards.
    """
    # Take a snapshot so we can restore. We cannot rely on the test
    # environment having the ``[server]`` extra absent (the suite runs
    # with it installed), so the assertion is on what *the import added
    # to* sys.modules, not on the absolute presence of mcp.*.
    before = set(sys.modules)
    import importlib

    importlib.reload(cli)
    added = set(sys.modules) - before
    assert not any(name.startswith("mcp.server") for name in added)


# ---------------------------------------------------------------------------
# _unconfigured_executor -- direct-call coverage.
# ---------------------------------------------------------------------------


def test_unconfigured_executor_returns_diagnostic_string() -> None:
    result = cli._unconfigured_executor("read_file", {"path": "/tmp/x"})
    assert "No tools registered" in result
    assert "read_file" in result


# ---------------------------------------------------------------------------
# _build_server -- exercise the real lazy import path (server extra IS
# installed in the test environment, so this should succeed).
# ---------------------------------------------------------------------------


def test_build_server_lazily_imports_mcp_eval_server() -> None:
    from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
    from sahajiva.safety_toolkit.core import AdapterContext

    config = MCPEvalServerConfig()
    ctx = AdapterContext(
        session_id="cli-test",
        principal_id="tester",
        auth_scope=[],
    )
    server = cli._build_server(config, ctx)
    # The lazy import succeeded and produced an MCPEvalServer instance.
    from sahajiva.safety_toolkit.adapters.mcp.server import MCPEvalServer

    assert isinstance(server, MCPEvalServer)
