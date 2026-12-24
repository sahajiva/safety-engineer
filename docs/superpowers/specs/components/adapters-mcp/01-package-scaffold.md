# Task 1: Package scaffold + MCPEvalServerConfig

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/adapters-mcp/` skeleton + `MCPEvalServerConfig` (extends `core.Settings`) + skeleton `MCPEvalServer` class (full implementation in task 2).

## 2. Inputs

- `components/adapters-mcp/overview.md`
- `2026-05-14-conventions.md` §3, §11 (Python layout, config patterns)
- `sahajiva-safety-toolkit-core` (Settings, AdapterError, ConfigError, AdapterContext)
- MCP Python SDK (`mcp>=1.0`) — API surface for server construction

## 3. Outputs

```
packages/adapters-mcp/
├── pyproject.toml               # core + mcp deps
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── __init__.py              # initial: re-export config + skeleton server
│   ├── server.py                # skeleton MCPEvalServer
│   └── config.py                # MCPEvalServerConfig
└── tests/
    ├── conftest.py
    ├── test_config.py
    └── test_server_skeleton.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Required: `sahajiva-safety-toolkit-core>=0.1.0`, `mcp>=1.0`, `pydantic-settings>=2.0`, `uvicorn>=0.30`
- Dev: `pytest`, `pytest-asyncio`

### 4.2 `MCPEvalServerConfig`

```python
from sahajiva.safety_toolkit.core import Settings

class MCPEvalServerConfig(Settings):
    """Config for the MCP eval server."""
    model_config = SettingsConfigDict(env_prefix="SAFETY_TOOLKIT_MCP_", env_file=".env")

    server_name: str = "safety-toolkit-mcp-server"
    transport: Literal["stdio", "http"] = "stdio"
    http_host: str = "0.0.0.0"
    http_port: int = 8000
    policy_file: Path | None = None
    tool_executor: Literal["passthrough", "sandbox"] = "sandbox"
```

### 4.3 `MCPEvalServer` skeleton

Skeleton only — full implementation in task 2. Defines:
- Constructor accepting `MCPEvalServerConfig` + `AdapterContext`
- Stub `run()` method that raises `NotImplementedError("Implemented in task 2")` — **out-of-phase marker** with bd issue reference per DoD §8.4
- Stub `events` property returning `[]`

This is the **only** place in adapters-mcp where `NotImplementedError` is acceptable, and only because the immediate next task (task 2) replaces it. After task 2, no `NotImplementedError` remains.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; mcp dep pinned | `uv lock` |
| 2 | Package installable in clean venv | `pip install` |
| 3 | `from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig` works | REPL |
| 4 | `MCPEvalServerConfig()` constructs with defaults | `test_config.py` |
| 5 | Env vars override defaults (`SAFETY_TOOLKIT_MCP_TRANSPORT=http`) | `test_config.py` |
| 6 | Skeleton `MCPEvalServer.run()` raises `NotImplementedError` with phase marker pointing to task 2's bd issue | `test_server_skeleton.py` |
| 7 | Type check passes | `pyright` |
| 8 | Coverage ≥85% on `config.py` (server is mostly skeleton; coverage caught up in task 2) | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. **EXCEPTION:** task-2-pending `NotImplementedError` in `MCPEvalServer.run()` is permitted *only here* with explicit `# TODO(task-2 bd:<id>):` marker. Removed in task 2.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The NotImplementedError-with-marker exception** is per DoD §8.4 (out-of-phase work allowed with markers). Document carefully in PR description so reviewers know it's removed in the next PR.
- **`pydantic-settings` env_prefix is `SAFETY_TOOLKIT_MCP_`** — distinct from `core.Settings` `SAFETY_TOOLKIT_`. Prevents config namespace collision.
