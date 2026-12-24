# SPDX-License-Identifier: Apache-2.0

"""Markdown content indexer for the docs MCP server.

This module is the in-memory bridge between the docs-site source tree
(``apps/docs-site/src/content/docs/``) and the MCP resource layer that
lands in tasks 3 + 4 (``se-wed`` + ``se-53o``). It walks the configured
content root, parses each ``.md`` / ``.mdx`` file into a
:class:`DocumentContent`, and indexes the result by route-relative path.

Per ``docs/superpowers/specs/components/docs-mcp/02-content-indexer.md``
§4 the public surface is intentionally small:

* :class:`DocumentContent` -- Pydantic model carrying the parsed
  payload (path, title, content, last-modified, sidebar label, full
  front-matter).
* :class:`ContentIndexer` -- read-many, refresh-when-asked store keyed
  by route-relative path.

The indexer is **deliberately synchronous**. Phase 1 corpus is on the
order of one hundred markdown files; ``Path.rglob`` over a local
checkout is microseconds. Async + ``watchdog``-style live reloading is
deferred to Phase 2 per the spec's §8 notes.

MDX support is also Phase 1 minimal -- ``.mdx`` files are treated as
plain markdown; React imports embedded in the document survive in the
``content`` field unparsed. Proper MDX AST handling is Phase 2.

Title resolution follows the precedence the spec mandates:
front-matter ``title`` -> first H1 heading (``# Heading``) -> file stem
(e.g. ``taxonomy.md`` -> ``"taxonomy"``). Empty / missing front-matter
yields an empty ``frontmatter`` dict and a ``None`` ``sidebar_label``;
the document is still indexed.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field

from sahajiva.safety_toolkit.core.errors import ConfigError

__all__ = [
    "ContentIndexer",
    "DocumentContent",
]


# Front-matter is fenced by exactly three hyphens on a line of their own
# at the very top of the file (Astro / Starlight / Jekyll convention).
# We accept either Unix or CRLF line endings on the closing fence so a
# Windows-edited markdown file does not silently lose its front-matter.
_FRONT_MATTER_PATTERN = re.compile(
    r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z",
    re.DOTALL,
)

# First-H1 fallback for title resolution. Only the leading H1 counts;
# subsequent H1s (rare in well-structured docs) are ignored. ``re.M`` so
# the anchor matches at the start of any line, not just the document.
_H1_PATTERN = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)

# File extensions the indexer recognises. Mirrors the spec's "all
# ``*.md`` and ``*.mdx`` files in the content root are indexed" AC.
_INDEXED_SUFFIXES: frozenset[str] = frozenset({".md", ".mdx"})


class DocumentContent(BaseModel):
    """A single indexed markdown document.

    Attributes:
        path: Route-relative path used as the index key. Derived from
            the source file's location relative to the content root,
            with the ``.md`` / ``.mdx`` extension stripped. For example
            ``concepts/taxonomy.md`` becomes ``"concepts/taxonomy"``.
            ``index.md`` at the content root becomes ``"index"`` (the
            MCP server layer translates that to its public route).
        title: Human-readable title. Resolved from front-matter
            ``title`` first, then the first H1 in the body, then the
            filename stem.
        content: Markdown body with the front-matter fence (if any)
            stripped. The leading newline immediately after the closing
            fence is also consumed so the body starts at its first real
            line.
        last_modified: File modification time in UTC. Used by the
            search layer (se-53o) for sort-by-recent and by the
            webhook refresh path (se-5dh) to skip files whose mtime
            has not changed.
        sidebar_label: Optional Starlight sidebar label. Pulled from
            ``frontmatter["sidebar"]["label"]`` (the Starlight nested
            convention) or a top-level ``sidebar_label`` key (the flat
            shape some docs use). ``None`` when neither is present.
        frontmatter: Full YAML front-matter as a dict. Empty dict when
            the document has no front-matter fence or the fence parses
            to ``None`` (e.g. an empty fence).
    """

    # ``DocumentContent`` is a value object; ``frozen=True`` so the
    # indexer can hand instances back to callers without worrying about
    # mutation. ``str_strip_whitespace`` would be wrong here -- the
    # markdown body intentionally preserves trailing whitespace inside
    # code fences -- so it is left off.
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str = Field(min_length=1)
    title: str = Field(min_length=1)
    content: str
    last_modified: datetime
    sidebar_label: str | None = None
    frontmatter: dict[str, Any] = Field(default_factory=dict)


class ContentIndexer:
    """In-memory route -> :class:`DocumentContent` index.

    The indexer reads the docs-site source tree at construction or on
    explicit :meth:`reindex` and stores the result in process memory.
    Phase 1 is read-only from the indexer's perspective; the GitHub
    webhook (se-5dh) calls :meth:`reindex` to pick up new commits.

    Args:
        content_root: Filesystem path to the docs content tree
            (typically ``apps/docs-site/src/content/docs``). Both
            relative and absolute paths are accepted; the path is
            resolved at :meth:`reindex` time so a change of working
            directory between construction and reindex does not strand
            a relative root pointing at the wrong tree.

    Example:
        >>> indexer = ContentIndexer(Path("docs/content"))
        >>> count = indexer.reindex()
        >>> doc = indexer.get("concepts/taxonomy")
    """

    def __init__(self, content_root: Path) -> None:
        self.content_root: Path = content_root
        self._index: dict[str, DocumentContent] = {}
        self._last_indexed_at: datetime | None = None

    @property
    def count(self) -> int:
        """Number of documents currently indexed."""
        return len(self._index)

    @property
    def last_indexed_at(self) -> datetime | None:
        """UTC timestamp of the most recent successful :meth:`reindex`.

        ``None`` until :meth:`reindex` has run at least once. Set even
        when the index is empty (an indexed-but-empty content root is a
        legitimate state, not a failure).
        """
        return self._last_indexed_at

    def reindex(self) -> int:
        """Re-scan the content root; return the number of indexed documents.

        A non-existent ``content_root`` raises :class:`ConfigError`. A
        ``content_root`` that exists but contains no markdown files
        produces an empty index (returns ``0``); this is not an error
        because freshly-cloned worktrees and tests both legitimately
        run against an empty tree before content is checked in.

        Re-indexing replaces the in-memory index wholesale; entries for
        files that no longer exist on disk disappear, and entries for
        files whose mtime changed are refreshed with the new payload.

        Raises:
            ConfigError: When ``content_root`` does not exist or is not
                a directory. The error wraps the underlying ``OSError``
                so callers see a stable ``error_code="E1008"``.
        """
        root = self.content_root.resolve()
        if not root.exists():
            raise ConfigError(
                f"Content root does not exist: {self.content_root}",
                content_root=str(self.content_root),
            )
        if not root.is_dir():
            raise ConfigError(
                f"Content root is not a directory: {self.content_root}",
                content_root=str(self.content_root),
            )

        new_index: dict[str, DocumentContent] = {}
        # ``rglob("*")`` + suffix filter is one tree walk instead of
        # two (``rglob("*.md")`` then ``rglob("*.mdx")``). With ~100
        # files the perf difference is negligible; correctness-wise
        # the single walk avoids a duplicate-key collision if a path
        # ever ends up matching both globs.
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in _INDEXED_SUFFIXES:
                continue
            doc = self._parse_document(file_path, root)
            new_index[doc.path] = doc

        self._index = new_index
        self._last_indexed_at = datetime.now(UTC)
        return len(new_index)

    def get(self, path: str) -> DocumentContent | None:
        """Return the document at ``path`` or ``None`` if missing.

        ``path`` is the route-relative key produced by :meth:`reindex`
        (e.g. ``"concepts/taxonomy"``). This is intentionally tolerant
        of an unknown path -- the MCP resource layer (se-wed) maps
        ``None`` to a structured "resource not found" response rather
        than a 500.
        """
        return self._index.get(path)

    def all_paths(self) -> list[str]:
        """Return every indexed path, sorted alphabetically.

        Sorted output gives the search layer (se-53o) a deterministic
        iteration order for tie-breaking and makes test assertions
        order-independent.
        """
        return sorted(self._index.keys())

    def _parse_document(self, file_path: Path, root: Path) -> DocumentContent:
        """Parse one markdown file into a :class:`DocumentContent`.

        Args:
            file_path: Absolute path to the markdown file.
            root: Resolved ``content_root`` -- used so the route key is
                derived against the same path the existence check
                above confirmed.

        Raises:
            ConfigError: When the file cannot be read, when the
                front-matter fence is present but does not parse as
                YAML, or when the front-matter parses to a non-mapping
                (e.g. a top-level YAML list).
        """
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(
                f"Failed to read docs file {file_path}: {exc}",
                docs_file=str(file_path),
            ) from exc

        frontmatter, body = _split_front_matter(raw_text, file_path)
        relative_path = file_path.relative_to(root).with_suffix("")
        # ``PurePath.as_posix`` so Windows runs of the indexer still
        # produce ``concepts/taxonomy`` rather than ``concepts\taxonomy``;
        # the route key is a logical identifier, not a filesystem path.
        route_path = relative_path.as_posix()

        title = _resolve_title(frontmatter, body, file_path)
        sidebar_label = _resolve_sidebar_label(frontmatter)
        last_modified = datetime.fromtimestamp(
            file_path.stat().st_mtime,
            tz=UTC,
        )

        return DocumentContent(
            path=route_path,
            title=title,
            content=body,
            last_modified=last_modified,
            sidebar_label=sidebar_label,
            frontmatter=frontmatter,
        )


def _split_front_matter(
    raw_text: str,
    file_path: Path,
) -> tuple[dict[str, Any], str]:
    """Split a markdown document into (front-matter dict, body string).

    A document without a leading ``---`` fence returns ``({}, raw_text)``
    unchanged. A fence whose contents parse to ``None`` (an empty
    fence) also returns an empty dict so the rest of the indexer never
    has to special-case ``None``.

    Raises:
        ConfigError: When the YAML inside the fence is malformed or
            parses to a non-mapping value.
    """
    match = _FRONT_MATTER_PATTERN.match(raw_text)
    if match is None:
        return {}, raw_text

    fence_text, body = match.group(1), match.group(2)
    try:
        parsed = yaml.safe_load(fence_text)
    except yaml.YAMLError as exc:
        raise ConfigError(
            f"Front-matter in {file_path} is not valid YAML: {exc}",
            docs_file=str(file_path),
        ) from exc

    if parsed is None:
        return {}, body
    if not isinstance(parsed, dict):
        raise ConfigError(
            f"Front-matter in {file_path} must be a YAML mapping, got {type(parsed).__name__}.",
            docs_file=str(file_path),
        )
    # ``yaml.safe_load`` returns ``Any``; the ``isinstance(parsed, dict)``
    # narrow above gives us a ``dict[Unknown, Unknown]``. Cast to
    # ``dict[object, object]`` so the per-key isinstance check below is
    # not flagged as redundant -- YAML legitimately can produce
    # non-string keys (e.g. ``42: foo``) and we reject those explicitly.
    parsed_dict = cast("dict[object, object]", parsed)
    typed: dict[str, Any] = {}
    for key, value in parsed_dict.items():
        if not isinstance(key, str):
            raise ConfigError(
                f"Front-matter in {file_path} contains a non-string key: {key!r}",
                docs_file=str(file_path),
            )
        typed[key] = value
    return typed, body


def _resolve_title(
    frontmatter: dict[str, Any],
    body: str,
    file_path: Path,
) -> str:
    """Resolve the document title per the spec's precedence rules.

    Order: front-matter ``title`` (when a non-empty string) -> first
    ``# Heading`` line in the body -> the file stem. The stem fallback
    guarantees every indexed document has a title without requiring
    callers to handle a ``None``.
    """
    fm_title = frontmatter.get("title")
    if isinstance(fm_title, str) and fm_title.strip():
        return fm_title.strip()
    h1_match = _H1_PATTERN.search(body)
    if h1_match is not None:
        candidate = h1_match.group(1).strip()
        if candidate:
            return candidate
    return file_path.stem


def _resolve_sidebar_label(frontmatter: dict[str, Any]) -> str | None:
    """Pull a sidebar label from the two front-matter shapes we see.

    Starlight's canonical shape nests the label under
    ``sidebar.label``; some legacy docs use a flat ``sidebar_label``
    key. We accept either. A non-string value (e.g. someone wrote
    ``sidebar_label: 42``) is ignored rather than raised -- the
    indexer's job is to surface content, not police every minor
    front-matter typo.
    """
    sidebar = frontmatter.get("sidebar")
    if isinstance(sidebar, dict):
        sidebar_dict = cast("dict[str, Any]", sidebar)
        label = sidebar_dict.get("label")
        if isinstance(label, str) and label.strip():
            return label.strip()
    flat = frontmatter.get("sidebar_label")
    if isinstance(flat, str) and flat.strip():
        return flat.strip()
    return None
