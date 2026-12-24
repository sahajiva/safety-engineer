# SPDX-License-Identifier: Apache-2.0

"""BM25 search over the docs MCP content index.

This module is the search layer that sits on top of the
:class:`~safety_engineer_docs_mcp.content_indexer.ContentIndexer`. It
builds an in-memory BM25 index from the indexer's documents and answers
keyword queries with ranked :class:`SearchHit` results.

Per ``docs/superpowers/specs/components/docs-mcp/04-search-tool.md``
§4 the public surface is intentionally small:

* :class:`SearchHit` -- Pydantic model carrying one hit (path, title,
  score, snippet excerpt).
* :class:`BM25Search` -- builds and queries the BM25 index.

Phase 1 deliberately uses naive ``\\w+`` tokenization (no stemming, no
stopword removal). The Phase 1 corpus is on the order of one hundred
markdown files and the quality bar is "find the right page", not
"semantic relevance". Stemming, stopwords, and embedding-based search
are deferred to Phase 2 per the spec's §8 notes.

The MCP server layer (se-wed) wires :meth:`BM25Search.search` into the
``search`` MCP tool; the webhook refresh (se-5dh) calls
:meth:`BM25Search.refresh` after the indexer reindexes so the BM25
index never drifts from the underlying corpus.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from rank_bm25 import BM25Okapi  # pyright: ignore[reportMissingTypeStubs]

    from safety_engineer_docs_mcp.content_indexer import ContentIndexer

__all__ = [
    "BM25Search",
    "SearchHit",
]


# Snippet window: characters of context to surface around the first
# query-token match. ~200 chars is the spec's stated target; we split
# the budget evenly to either side of the match so the matched token is
# centred in the excerpt.
_SNIPPET_RADIUS = 100

# Maximum snippet length used as a fallback when no query token matches
# in the document body (e.g. a query that hit only via the title /
# frontmatter that the BM25 index is built over). Using the head of the
# document keeps the response useful and bounded.
_SNIPPET_FALLBACK_LENGTH = 200

# Tokenizer pattern. ``\w+`` matches Unicode word characters by default
# in Python 3, which is what we want for an OSS docs corpus that mixes
# English, code identifiers, and the occasional accented author name.
_TOKEN_PATTERN = re.compile(r"\w+")


class SearchHit(BaseModel):
    """A single ranked search result.

    Attributes:
        path: Route-relative path of the matching document, identical
            to the key returned by
            :meth:`ContentIndexer.all_paths`. The MCP server layer maps
            this to the ``docs://safety-engineer/<path>`` resource URI.
        title: Human-readable title sourced from the indexer's
            :class:`DocumentContent`. Surfaced verbatim so the search
            tool result mirrors what the resource would render.
        score: Raw BM25 score. Higher is better. Not normalised --
            ranking inside one query is meaningful, but absolute values
            are not comparable across queries.
        snippet: Up to ~200-character excerpt of the document content
            centred on the first query-token match, with leading /
            trailing ellipses when the excerpt was truncated. Falls back
            to the document head when the match was driven entirely by
            non-body text (e.g. title-only hits).
    """

    # Hits are value objects; ``frozen=True`` lets the server layer
    # cache or reorder result lists without worrying about callers
    # mutating individual entries.
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str = Field(min_length=1)
    title: str = Field(min_length=1)
    score: float
    snippet: str


class BM25Search:
    """In-memory BM25 search over a :class:`ContentIndexer`.

    The search wraps an indexer rather than owning its corpus so the
    webhook refresh path (se-5dh) can drive a single reindex through
    the indexer and then call :meth:`refresh` on every search instance
    that observes it.

    Args:
        indexer: The content indexer whose documents form the BM25
            corpus. The indexer must have been reindexed at least once
            before construction; an empty indexer is acceptable and
            produces a search instance that returns no hits.

    Example:
        >>> indexer = ContentIndexer(Path("docs/content"))
        >>> indexer.reindex()
        >>> search = BM25Search(indexer)
        >>> hits = search.search("taxonomy")
        >>> hits[0].path
        'concepts/taxonomy'
    """

    def __init__(self, indexer: ContentIndexer) -> None:
        self._indexer = indexer
        # ``_paths`` and ``_bm25`` are kept in lockstep: ``_paths[i]``
        # is the path whose tokenised body produced the i-th BM25
        # corpus document. ``refresh`` rebuilds both atomically.
        self._paths: list[str] = []
        self._bm25: BM25Okapi | None = None
        self.refresh()

    @property
    def document_count(self) -> int:
        """Number of documents currently in the BM25 index."""
        return len(self._paths)

    def refresh(self) -> None:
        """Rebuild the BM25 index from the wrapped indexer.

        Call this after :meth:`ContentIndexer.reindex` so the search
        layer reflects the new corpus. Cheap on the Phase 1 scale (~100
        documents); rebuild rather than incremental update is the
        deliberate Phase 1 trade-off per the spec's §8 notes.

        An empty indexer is a legitimate state -- it leaves the BM25
        index unset and :meth:`search` short-circuits to an empty
        result list. ``rank_bm25`` raises on an empty corpus, so we
        guard the construction explicitly rather than letting the
        library exception escape.
        """
        paths = self._indexer.all_paths()
        corpus: list[list[str]] = []
        for path in paths:
            doc = self._indexer.get(path)
            # ``get`` returning ``None`` after ``all_paths`` listed the
            # key would mean the indexer mutated mid-refresh, which is
            # not a state we expect in Phase 1 (the indexer is
            # synchronous and single-threaded). Skip rather than crash
            # so a future concurrent refresh still produces a usable
            # index instead of a 500.
            if doc is None:
                continue
            corpus.append(_tokenize(doc.content))

        self._paths = paths[: len(corpus)] if len(corpus) != len(paths) else paths
        if not corpus:
            self._bm25 = None
            return
        # ``rank_bm25`` ships without type stubs and pulls numpy in
        # transitively. We import lazily so ``import
        # safety_engineer_docs_mcp`` (which re-exports this module) does
        # not pay the numpy startup cost up front -- and so coverage
        # tooling that traces the package can boot without tripping
        # numpy's "cannot load module more than once" guard.
        from rank_bm25 import BM25Okapi  # pyright: ignore[reportMissingTypeStubs]

        self._bm25 = BM25Okapi(corpus)

    def search(self, query: str, *, top_k: int = 5) -> list[SearchHit]:
        """Rank documents by BM25 score and return the top ``top_k``.

        Args:
            query: Free-text query. Tokenised the same way as the
                corpus (``\\w+``). An empty or whitespace-only query
                returns an empty list rather than raising -- the MCP
                tool layer treats "no query" as "no results", not as
                an error.
            top_k: Maximum number of hits to return. Must be positive;
                a non-positive value returns an empty list. Defaults
                to 5.

        Returns:
            Hits sorted by descending BM25 score. Documents whose
            score is zero or negative are filtered out so a query that
            matches nothing returns ``[]`` rather than a list of
            zero-score noise.
        """
        if top_k <= 0:
            return []
        if self._bm25 is None:
            return []
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        # ``get_scores`` returns a numpy array of floats; cast to a
        # plain Python ``float`` per element below. ``rank_bm25``'s
        # signature is partially Unknown to pyright (no stubs), so we
        # silence the member-type warning at the call site rather than
        # littering the file with type-stub shims.
        raw_scores = cast(
            "Any",
            self._bm25.get_scores(query_tokens),  # pyright: ignore[reportUnknownMemberType]
        )
        scored: list[tuple[str, float]] = [
            (self._paths[idx], float(raw_scores[idx])) for idx in range(len(self._paths))
        ]
        # Sort by score descending; break ties on the path so the order
        # is deterministic across runs (helps tests + makes the API
        # cacheable).
        scored.sort(key=lambda item: (-item[1], item[0]))

        hits: list[SearchHit] = []
        for path, score in scored[:top_k]:
            if score <= 0.0:
                continue
            doc = self._indexer.get(path)
            if doc is None:
                continue
            hits.append(
                SearchHit(
                    path=path,
                    title=doc.title,
                    score=score,
                    snippet=_build_snippet(doc.content, query_tokens),
                )
            )
        return hits


def _tokenize(text: str) -> list[str]:
    """Split ``text`` into lowercase ``\\w+`` tokens.

    Naive on purpose -- see module docstring. Returning a list (not a
    generator) so callers can re-iterate (BM25 scoring walks the query
    twice internally).
    """
    return [match.group(0).lower() for match in _TOKEN_PATTERN.finditer(text)]


def _build_snippet(content: str, query_tokens: list[str]) -> str:
    """Return a ~200-char excerpt of ``content`` around the first match.

    The function searches case-insensitively for the first occurrence
    of any query token, then returns ``content`` clipped to a window of
    ``_SNIPPET_RADIUS`` characters on either side of the match, with
    leading / trailing ellipses when the excerpt was truncated.

    When no query token appears in ``content`` (a title-only hit, say),
    we fall back to the head of the document. This keeps the snippet
    field useful and bounded -- never empty, never wildly long.
    Whitespace is collapsed so the excerpt renders cleanly in MCP
    clients that present results as a single line.
    """
    flat = _collapse_whitespace(content)
    if not flat:
        return ""

    match_index = _first_token_index(flat, query_tokens)
    if match_index is None:
        head = flat[:_SNIPPET_FALLBACK_LENGTH]
        if len(flat) > _SNIPPET_FALLBACK_LENGTH:
            return f"{head}..."
        return head

    start = max(0, match_index - _SNIPPET_RADIUS)
    end = min(len(flat), match_index + _SNIPPET_RADIUS)
    excerpt = flat[start:end]
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(flat) else ""
    return f"{prefix}{excerpt}{suffix}"


def _first_token_index(haystack_lower_source: str, query_tokens: list[str]) -> int | None:
    """Return the lowest index of any query token in ``haystack``.

    The match is case-insensitive against the lowercased haystack but
    returns the position in the original-cased string (which has the
    same length, so the index is identical). ``None`` when no token
    matches.
    """
    haystack_lower = haystack_lower_source.lower()
    best: int | None = None
    for token in query_tokens:
        if not token:
            continue
        idx = haystack_lower.find(token)
        if idx == -1:
            continue
        if best is None or idx < best:
            best = idx
    return best


# Whitespace-collapsing pattern -- tabs, newlines, runs of spaces all
# normalise to a single space. Compiled at module load.
_WHITESPACE_RUN = re.compile(r"\s+")


def _collapse_whitespace(text: str) -> str:
    """Collapse runs of whitespace and trim, so snippets render on one line."""
    return _WHITESPACE_RUN.sub(" ", text).strip()
