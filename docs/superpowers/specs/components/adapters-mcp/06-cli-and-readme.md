# Task 6: CLI + README + public API

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task — last task; freezes v0.1.0 contract
> **Dependencies:** tasks 1-5 (all must close first)
> **Parallelizable with:** none

---

## 1. Scope

`safety-toolkit-mcp-server` CLI entry point + sample config files + comprehensive README + `test_public_api.py`. Finalizes the package for v0.1.0-rcN release to TestPyPI.

## 2. Inputs

- `components/adapters-mcp/overview.md` §2 (public API)
- Tasks 1-5 source
- `2026-05-14-conventions.md` §7.1

## 3. Outputs

```
packages/adapters-mcp/
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── __init__.py              # final form: all public exports
│   ├── cli.py                   # `safety-toolkit-mcp-server` entry point
│   └── examples/                # sample config + tool definitions
│       ├── basic_config.yml
│       ├── sandbox_config.yml
│       └── tools_example.py
├── README.md                    # final form
├── pyproject.toml               # version finalized, CLI entry point declared
└── tests/
    ├── test_cli.py              # CLI smoke tests
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.adapters.mcp.server import MCPEvalServer
from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
from sahajiva.safety_toolkit.adapters.mcp.policy import ToolPolicy, ToolRule, PolicyDecision
from sahajiva.safety_toolkit.adapters.mcp.executors import (
    ToolExecutor,
    PassthroughExecutor,
    SandboxExecutor,
)

__all__ = [
    "MCPEvalServer",
    "MCPEvalServerConfig",
    "ToolPolicy",
    "ToolRule",
    "PolicyDecision",
    "ToolExecutor",
    "PassthroughExecutor",
    "SandboxExecutor",
]
```

### 4.2 CLI entry point

```python
# cli.py
import typer
from pathlib import Path

app = typer.Typer()

@app.command()
def serve(
    config: Path = typer.Option(..., "--config", "-c", help="Path to MCP server config YAML"),
):
    """Run an MCP eval server with the given config."""
    server_config = MCPEvalServerConfig.from_yaml(config)
    ctx = AdapterContext(...)  # built from config
    tools, executor = load_tools_and_executor(server_config)
    server = MCPEvalServer(server_config, ctx, tools, executor)
    asyncio.run(server.run())

if __name__ == "__main__":
    app()
```

Registered as `safety-toolkit-mcp-server` entry point in `pyproject.toml`.

### 4.3 README

- Purpose (the docs-mcp dogfooding angle)
- Install line
- Quick example: stdio mode for Claude Desktop integration (one-liner config)
- HTTP/SSE mode for production deployment
- Tool policy example
- Link to apps/docs-mcp as the reference dogfood instance
- License (Apache 2.0) + DCO

### 4.4 Sample configs

- `basic_config.yml` — minimal stdio config with passthrough executor
- `sandbox_config.yml` — sandbox mode with policy denying shell + DROP TABLE patterns

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 8 public symbols | `test_public_api.py` |
| 2 | CLI entry point `safety-toolkit-mcp-server` works (`--help` returns usage) | `test_cli.py` |
| 3 | CLI starts a server from a sample config file (smoke test, doesn't need to serve real traffic) | `test_cli.py` |
| 4 | README has: purpose, install, stdio example, HTTP example, policy example, dogfood note | inspection |
| 5 | Sample configs (`basic_config.yml`, `sandbox_config.yml`) load via `MCPEvalServerConfig.from_yaml` | test |
| 6 | `pyproject.toml` version `0.1.0`, classifiers + URLs set, CLI entry point declared | inspection |
| 7 | `uv build` produces wheel + sdist | `ls dist/` |
| 8 | Install in clean venv works; CLI entry point in PATH | manual smoke |
| 9 | All tests pass | `pytest packages/adapters-mcp/tests/` |
| 10 | Coverage ≥85% overall, ≥95% on `trace_emit.py` | `pytest --cov` |
| 11 | Type check + lint pass | `pyright`, `ruff` |
| 12 | No in-scope TODOs anywhere in adapters-mcp src | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 12 criteria met. Tagged `adapters-mcp/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The CLI is the user-facing entry point for `apps/docs-mcp`.** Make sure it's robust.
- **`MCPEvalServerConfig.from_yaml` doesn't exist yet** — add it in this task (small helper that loads YAML and constructs the model via Pydantic).
- **`py.typed` marker file** required at `src/sahajiva/safety_toolkit/adapters/mcp/py.typed`.
- **Don't ship sandbox-config defaults that look permissive.** The sample sandbox config should have a clear policy that demonstrates deny rules.
