# Task 2: Content indexer

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold)
> **Parallelizable with:** none directly; blocks tasks 3, 4

---

## 1. Scope

`content_indexer.py` — reads markdown files from `apps/docs-site/src/content/docs/`, parses them into an in-memory map of `path → DocumentContent`. Triggered on startup and on refresh webhook.

## 2. Inputs

- Task 1's `MCPDocsServerConfig`
- Docs site content tree (`apps/docs-site/src/content/docs/**/*.{md,mdx}`)
- `sahajiva-safety-toolkit-core` (ConfigError)

## 3. Outputs

```
apps/docs-mcp/
├── src/safety_toolkit_docs_mcp/
│   └── content_indexer.py       # ContentIndexer + DocumentContent
└── tests/
    ├── test_indexer.py
    └── fixtures/
        └── sample_docs/         # mini docs tree (3-5 markdown files)
```

## 4. Implementation notes

### 4.1 `DocumentContent`

```python
from pydantic import BaseModel
from datetime import datetime

class DocumentContent(BaseModel):
    path: str                    # e.g., "concepts/taxonomy"
    title: str                   # parsed from front-matter or first H1
    content: str                 # raw markdown content (without front-matter)
    last_modified: datetime      # file mtime
    sidebar_label: str | None    # parsed from Starlight front-matter
    frontmatter: dict            # full front-matter as dict
```

### 4.2 `ContentIndexer`

```python
class ContentIndexer:
    """Reads docs content from disk, parses markdown + front-matter, indexes by path."""

    def __init__(self, content_root: Path):
        self.content_root = content_root
        self._index: dict[str, DocumentContent] = {}
        self._last_indexed_at: datetime | None = None

    def reindex(self) -> int:
        """Re-scan the content root; returns number of documents indexed."""
        new_index: dict[str, DocumentContent] = {}
        for md_path in self.content_root.rglob("*.md"):
            doc = self._parse_document(md_path)
            new_index[doc.path] = doc
        for md_path in self.content_root.rglob("*.mdx"):
            doc = self._parse_document(md_path)
            new_index[doc.path] = doc
        self._index = new_index
        self._last_indexed_at = datetime.now(UTC)
        return len(new_index)

    def _parse_document(self, file_path: Path) -> DocumentContent:
        """Parse a markdown file with YAML front-matter."""
        ...

    def get(self, path: str) -> DocumentContent | None:
        return self._index.get(path)

    def all_paths(self) -> list[str]:
        return sorted(self._index.keys())

    @property
    def count(self) -> int:
        return len(self._index)
```

### 4.3 Path mapping

`apps/docs-site/src/content/docs/concepts/taxonomy.md` → indexed as `"concepts/taxonomy"`.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `ContentIndexer(root).reindex()` returns the number of indexed documents | test |
| 2 | All `*.md` and `*.mdx` files in the content root are indexed | test (with fixture tree of 3-5 files) |
| 3 | Paths correctly stripped of `.md` / `.mdx` extension and root prefix | test |
| 4 | Front-matter correctly parsed (YAML) | test |
| 5 | Documents without front-matter still indexed (with empty frontmatter dict) | test |
| 6 | `get(path)` returns the correct document; returns None for missing paths | test |
| 7 | Re-indexing replaces stale entries | test (modify file, reindex, verify update) |
| 8 | Coverage ≥85% on content_indexer.py | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **MDX support is minimal in Phase 1** — treat MDX as markdown; ignore React imports. Phase 2 adds proper MDX parsing.
- **Front-matter parsing** uses `python-frontmatter` or PyYAML — pick one and pin.
- **`pathlib.Path.rglob`** is sufficient for our scale (~100 docs). Phase 2 might add `watchdog` for live file-watching, but for now reindexing on webhook is fine.
- **Title extraction precedence:** front-matter `title` → first H1 → filename stem.
