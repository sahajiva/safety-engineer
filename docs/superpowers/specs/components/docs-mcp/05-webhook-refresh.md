# Task 5: GitHub webhook for content refresh

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1, 2
> **Parallelizable with:** task 4 (search)

---

## 1. Scope

GitHub webhook endpoint that triggers a content reindex when the docs repo is updated. Signature verification using GitHub's HMAC scheme. Triggers `ContentIndexer.reindex()` and `SearchEngine.reindex()`.

Provides fresh content within ~5 minutes of a commit to the docs without needing a redeploy.

## 2. Inputs

- Task 1's `MCPDocsServerConfig` (specifically `refresh_webhook_secret`)
- Task 2's `ContentIndexer`
- Task 4's `SearchEngine` (if shipped)
- GitHub webhook spec (HMAC-SHA256 signature in `X-Hub-Signature-256`)

## 3. Outputs

```
apps/docs-mcp/
├── src/safety_engineer_docs_mcp/
│   └── webhook.py               # WebhookHandler
└── tests/
    └── test_webhook.py
```

## 4. Implementation notes

### 4.1 `WebhookHandler`

```python
import hmac
import hashlib
from fastapi import HTTPException

class WebhookHandler:
    """Handles GitHub webhooks for content refresh."""

    def __init__(
        self,
        secret: str | None,
        indexer: ContentIndexer,
        search_engine: SearchEngine | None = None,
    ):
        self.secret = secret
        self.indexer = indexer
        self.search_engine = search_engine

    async def handle(self, body: bytes, signature: str | None) -> dict:
        """Validate signature, trigger reindex, return status."""
        if self.secret:
            if not signature or not self._verify_signature(body, signature):
                raise HTTPException(401, "Invalid signature")

        # Only react to push events
        try:
            payload = json.loads(body)
            event_type = payload.get("ref", "")
            if not event_type.startswith("refs/heads/main"):
                return {"status": "ignored", "reason": "not a push to main"}
        except (json.JSONDecodeError, KeyError):
            raise HTTPException(400, "Invalid payload")

        # Pull latest from git (in production deployment) — for now, just reindex
        count = self.indexer.reindex()
        if self.search_engine:
            self.search_engine.reindex()

        return {"status": "ok", "documents_indexed": count}

    def _verify_signature(self, body: bytes, signature: str) -> bool:
        """Verify GitHub HMAC-SHA256 signature."""
        if not signature.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(
            self.secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)
```

### 4.2 Fallback polling

If webhook fails (network, GitHub outage), a periodic refresh polls every `config.refresh_interval_seconds` (default 3600). Implementation:

```python
async def periodic_refresh(server: MCPDocsServer, interval: int):
    while True:
        await asyncio.sleep(interval)
        try:
            server.indexer.reindex()
            if server.search_engine:
                server.search_engine.reindex()
        except Exception as e:
            logger.error(f"Periodic refresh failed: {e}")
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `WebhookHandler.handle(...)` returns status="ok" for valid push to main with correct signature | test |
| 2 | Returns 401 for invalid signature when `secret` configured | test |
| 3 | Returns "ignored" for pushes to non-main branches | test |
| 4 | Returns 400 for invalid JSON payload | test |
| 5 | Triggers `ContentIndexer.reindex()` after successful validation | test (mock indexer; verify reindex called) |
| 6 | Triggers `SearchEngine.reindex()` if search engine provided | test |
| 7 | `secret=None` skips signature verification (dev mode) | test |
| 8 | Periodic refresh runs at configured interval | test (mocked asyncio.sleep) |
| 9 | Coverage ≥85% on webhook.py | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **HMAC signature verification is critical.** Without it, anyone can trigger reindexes (DoS risk).
- **`hmac.compare_digest`** for timing-safe comparison; don't use `==`.
- **GitHub sends a ping event** when a webhook is first configured. Handle gracefully (ignore, return 200).
- **In production, the webhook should trigger a `git pull` before reindex** — the docs content needs to be fresh on disk first. Task 6 (deploy) wires this in.
- **Periodic refresh is a safety net** — it doesn't need to be precise. Hourly is fine.
