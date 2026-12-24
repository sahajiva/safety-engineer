# Task 1: App scaffold + MCPDocsServerConfig

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` + `sahajiva-safety-toolkit-adapters-mcp` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `apps/docs-mcp/` skeleton + `MCPDocsServerConfig` (extends `core.Settings`) + skeleton MCP server class built on `sahajiva-safety-toolkit-adapters-mcp` primitives.

This is dogfooding: the docs MCP server is built using our own adapters-mcp framework. If we can't build a docs MCP server with our own MCP primitives, the framework's API is wrong.

## 2. Inputs

- `components/docs-mcp/overview.md`
- `sahajiva-safety-toolkit-core` (Settings, AdapterContext)
- `sahajiva-safety-toolkit-adapters-mcp` (MCPEvalServer, PassthroughExecutor as patterns)
- `mcp>=1.0`

## 3. Outputs

```
apps/docs-mcp/
├── pyproject.toml
├── README.md                    # placeholder
├── src/safety_toolkit_docs_mcp/
│   ├── __init__.py
│   ├── config.py                # MCPDocsServerConfig
│   └── server.py                # skeleton server (full impl in task 3)
└── tests/
    ├── conftest.py
    └── test_config.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-docs-mcp` (private deployment app; not published to PyPI)
- Required: `sahajiva-safety-toolkit-core>=0.1.0`, `sahajiva-safety-toolkit-adapters-mcp>=0.1.0`, `mcp>=1.0`, `httpx>=0.27`
- Dev: `pytest`, `pytest-asyncio`

### 4.2 `MCPDocsServerConfig`

```python
from sahajiva.safety_toolkit.core import Settings
from pydantic_settings import SettingsConfigDict
from pathlib import Path

class MCPDocsServerConfig(Settings):
    model_config = SettingsConfigDict(env_prefix="SAFETY_TOOLKIT_DOCS_MCP_")

    server_name: str = "safety-toolkit-docs"
    transport: Literal["stdio", "http"] = "http"
    http_host: str = "0.0.0.0"
    http_port: int = 8080
    docs_content_root: Path = Path("../docs-site/src/content/docs")
    refresh_webhook_secret: str | None = None       # for GitHub webhook auth
    refresh_interval_seconds: int = 3600             # fallback polling
```

### 4.3 Skeleton server

```python
class MCPDocsServer:
    """Serves docs content via MCP. Built on sahajiva-safety-toolkit-adapters-mcp primitives."""

    def __init__(self, config: MCPDocsServerConfig):
        self.config = config
        # full implementation in task 3
        raise NotImplementedError("Implemented in task 3 — tracked in se-xxxxxx")
```

Per DoD §8.4 — `NotImplementedError` with explicit phase marker is acceptable; task 3 replaces it.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid | `uv build` |
| 2 | `MCPDocsServerConfig()` constructs with defaults | test |
| 3 | Env vars override config (`SAFETY_TOOLKIT_DOCS_MCP_TRANSPORT=stdio`) | test |
| 4 | `docs_content_root` resolves to the docs-site content directory | test |
| 5 | Skeleton server's constructor raises NotImplementedError with task-3 marker | test |
| 6 | Type check passes | `pyright` |
| 7 | Coverage ≥85% on `config.py` | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. **EXCEPTION:** task-3-pending NotImplementedError in skeleton is permitted with marker.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **This is an app, not a library.** Not published to PyPI; deployed directly to Fly.io. `pyproject.toml` is for local install + lockfile, not distribution.
- **`docs_content_root` is relative to repo root** — `../docs-site/src/content/docs/` from this app's perspective.
- **Env prefix is `SAFETY_TOOLKIT_DOCS_MCP_`** to namespace-separate from other apps.
