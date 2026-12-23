# Task 6: Fly.io deployment

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1-5
> **Parallelizable with:** none

---

## 1. Scope

`Dockerfile`, `fly.toml`, deploy script, custom domain `mcp.sahajiva.org`. Implements HTTP transport for the MCP server. Replaces task-3's `_run_http` NotImplementedError marker.

CI deploys on merge to main.

## 2. Inputs

- Tasks 1-5 (all source must work)
- Fly.io account + `flyctl` CLI
- Domain `sahajiva.org` registered (see launch coordination)

## 3. Outputs

```
apps/docs-mcp/
├── Dockerfile                   # Python 3.12-slim base
├── fly.toml                     # Fly.io app config
├── .dockerignore
├── src/safety_engineer_docs_mcp/
│   ├── server.py                # _run_http implementation added
│   └── asgi_app.py              # Starlette ASGI app factory
├── deploy/
│   ├── README.md
│   └── setup-fly.sh             # one-time Fly setup script
└── .github/workflows/deploy-docs-mcp.yml  # CI deploy on merge to main (separate workflow file)
```

## 4. Implementation notes

### 4.1 `Dockerfile`

```dockerfile
FROM python:3.12-slim

WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Copy lockfile + manifests
COPY pyproject.toml uv.lock ./

# Install deps
RUN uv sync --frozen --no-dev

# Copy source
COPY src ./src

# Copy docs content (from sibling app)
# Note: in production, this is git-cloned via a startup script; for the Docker image
# we bake in a copy and let webhook updates pull fresh content.

EXPOSE 8080
CMD ["uv", "run", "python", "-m", "safety_engineer_docs_mcp.main"]
```

### 4.2 `fly.toml`

```toml
app = "safety-engineer-docs-mcp"
primary_region = "iad"  # or whichever Fly region

[build]

[env]
  SAFETY_ENGINEER_DOCS_MCP_TRANSPORT = "http"
  SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT = "8080"

[http_service]
  internal_port = 8080
  force_https = true
  auto_stop_machines = true
  auto_start_machines = true
  min_machines_running = 1

[[vm]]
  memory = "512mb"
  cpu_kind = "shared"
  cpus = 1
```

### 4.3 ASGI app (`asgi_app.py`)

```python
from starlette.applications import Starlette
from starlette.routing import Route, Mount
from mcp.server.sse import SseServerTransport

def create_app(config: MCPDocsServerConfig, indexer, search_engine, webhook_handler):
    sse_transport = SseServerTransport("/messages/")

    async def handle_sse(request):
        ...

    async def handle_webhook(request):
        body = await request.body()
        signature = request.headers.get("X-Hub-Signature-256")
        return await webhook_handler.handle(body, signature)

    app = Starlette(routes=[
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
        Route("/webhook", endpoint=handle_webhook, methods=["POST"]),
        Route("/health", endpoint=lambda r: PlainTextResponse("ok")),
    ])
    return app
```

### 4.4 `_run_http` in server.py

```python
async def _run_http(self):
    from .asgi_app import create_app
    import uvicorn
    app = create_app(self.config, self.indexer, self.search_engine, self.webhook_handler)
    config = uvicorn.Config(app, host=self.config.http_host, port=self.config.http_port)
    server = uvicorn.Server(config)
    await server.serve()
```

### 4.5 CI workflow

```yaml
# .github/workflows/deploy-docs-mcp.yml
name: Deploy docs-mcp
on:
  push:
    branches: [main]
    paths: ['apps/docs-mcp/**']
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: superfly/flyctl-actions/setup-flyctl@master
      - run: flyctl deploy --remote-only --config apps/docs-mcp/fly.toml
        working-directory: apps/docs-mcp
        env:
          FLY_API_TOKEN: ${{ secrets.FLY_API_TOKEN }}
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `Dockerfile` builds locally (`docker build .`) | manual |
| 2 | `fly.toml` valid (`fly config validate`) | manual |
| 3 | `_run_http` implemented; task-3 NotImplementedError marker removed | inspect |
| 4 | Health endpoint `/health` returns 200 | local manual test |
| 5 | Webhook endpoint `/webhook` accepts POST with valid signature | test |
| 6 | Fly deploy succeeds (`flyctl deploy --remote-only`) | manual |
| 7 | `mcp.sahajiva.org` resolves and returns MCP server on `/sse` | manual (after DNS configured) |
| 8 | CI workflow deploys on merge to main | observation on first PR merge |
| 9 | Coverage on `_run_http` and asgi_app.py reasonable (these are deployment-side; hard to fully unit-test) | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met. The Phase 1 exit-criterion-7 ("`mcp.sahajiva.org` connectable from Claude Desktop/Cursor") verification depends on this deployment + DNS being live.

## 7. Time estimate

2 hours (more if it's anyone's first Fly.io deploy).

## 8. Notes / gotchas

- **`flyctl auth login`** must be done once interactively before CI; FLY_API_TOKEN secret needed in GitHub.
- **Domain DNS** is a separate concern — add CNAME `mcp` pointing to `<app>.fly.dev` after Fly app is created.
- **`min_machines_running = 1`** keeps the server warm; without it, first request after idle has 5+ second cold start.
- **uv in Docker** is the modern Python install path. Make sure the `uv.lock` is committed and frozen.
