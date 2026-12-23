# Task 4: Search tool

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1, 2, 3
> **Parallelizable with:** task 5 (webhook)

---

## 1. Scope

`search` tool implementation. Returns matches with `path`, `title`, `snippet`. Uses BM25 ranking over the indexed documents.

Phase 1: in-memory BM25 (via `rank-bm25` library or hand-rolled). Phase 2 considers Pagefind integration for richer search.

## 2. Inputs

- Task 2's `ContentIndexer`
- Task 3's `MCPDocsServer` (extends its `call_tool` handler to support `search`)

## 3. Outputs

```
apps/docs-mcp/
├── src/safety_engineer_docs_mcp/
│   └── search.py                # SearchEngine + tool integration
└── tests/
    └── test_search.py
```

## 4. Implementation notes

### 4.1 `SearchEngine`

```python
from rank_bm25 import BM25Okapi
import re

class SearchResult(BaseModel):
    path: str
    title: str
    snippet: str                 # ~200 chars around the first match
    score: float

class SearchEngine:
    """In-memory BM25 search over indexed documents."""

    def __init__(self, indexer: ContentIndexer):
        self.indexer = indexer
        self._bm25: BM25Okapi | None = None
        self._paths: list[str] = []
        self.reindex()

    def reindex(self):
        """Rebuild the BM25 index from the content indexer."""
        self._paths = sorted(self.indexer.all_paths())
        corpus = [self._tokenize(self.indexer.get(p).content) for p in self._paths]
        self._bm25 = BM25Okapi(corpus)

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query_tokens = self._tokenize(query)
        scores = self._bm25.get_scores(query_tokens)
        # Sort by score descending; take top `limit`
        ranked = sorted(zip(self._paths, scores), key=lambda x: -x[1])[:limit]
        return [
            SearchResult(
                path=path,
                title=self.indexer.get(path).title,
                snippet=self._snippet(self.indexer.get(path).content, query),
                score=score,
            )
            for path, score in ranked if score > 0
        ]

    def _tokenize(self, text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def _snippet(self, content: str, query: str) -> str:
        """Return ~200 chars around the first query-token match."""
        ...
```

### 4.2 Add to MCP server

Extend task 3's `call_tool` handler:

```python
elif name == "search":
    query = arguments["query"]
    limit = arguments.get("limit", 10)
    results = self.search_engine.search(query, limit=limit)
    return [TextContent(type="text", text=json.dumps([r.model_dump() for r in results]))]
```

And `list_tools` to include the `search` tool descriptor.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `SearchEngine.search("taxonomy")` returns relevant results when fixture contains taxonomy docs | test |
| 2 | Results sorted by BM25 score descending | test |
| 3 | `limit` parameter respected | test |
| 4 | Empty query returns empty results | test |
| 5 | Query with no matches returns empty results (not error) | test |
| 6 | Snippet includes ~200 chars around match | test |
| 7 | MCP `search` tool callable via MCP client; returns JSON list | test (round-trip) |
| 8 | `reindex()` rebuilds index after content updates | test |
| 9 | Coverage ≥85% on search.py | `pytest --cov` |
| 10 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 met.

## 7. Time estimate

2.5 hours.

## 8. Notes / gotchas

- **`rank-bm25` dep** is small (~50 KB). Add to pyproject.toml.
- **Tokenization is naive.** Phase 1 uses `\w+` regex — no stemming, no stopword removal. Sufficient for docs search. Phase 2 can add proper NLP.
- **Snippet generation** — find first query token in content; return content[max(0, idx-100) : idx+100] with `...` ellipses on both sides if truncated.
- **BM25 vs. embeddings** — Phase 1 deliberately avoids LLM embeddings (no model dep, no inference cost). Phase 2 can layer semantic search on top.
