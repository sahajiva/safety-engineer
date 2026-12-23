# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety_engineer_docs_mcp.search``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
docs-mcp/04-search-tool.md`` §5):

* AC1 -- ``search("taxonomy")`` returns relevant results when the
  fixture contains taxonomy docs.
* AC2 -- Results sorted by BM25 score descending.
* AC3 -- ``top_k`` parameter respected.
* AC4 -- Empty query returns empty results.
* AC5 -- Query with no matches returns empty results (not an error).
* AC6 -- Snippet includes ~200 chars around the first match.
* AC8 -- ``refresh()`` rebuilds the BM25 index after content updates.
* AC9 -- Coverage >=85% on ``search.py`` (>=90% per orchestrator
  brief; ``--cov-fail-under=90`` enforces).

AC7 (MCP round-trip) lives in the server-task test suite (``se-wed``)
since it exercises the wired-up MCP tool, not the search class in
isolation. AC10 (pyright strict) is enforced by CI, not a runtime
test.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from safety_engineer_docs_mcp import BM25Search, ContentIndexer, SearchHit
from safety_engineer_docs_mcp.content_indexer import DocumentContent
from safety_engineer_docs_mcp.search import (
    _build_snippet,  # pyright: ignore[reportPrivateUsage]
    _first_token_index,  # pyright: ignore[reportPrivateUsage]
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write(path: Path, body: str) -> Path:
    """Create parent dirs and write ``body`` to ``path``; return ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def _seed_corpus(root: Path) -> None:
    """Lay out a small representative corpus the AC tests share.

    Mirrors the indexer's seed corpus shape (front-matter + body, mixed
    flat / nested directories) so AC tests reflect realistic ranking.
    """
    _write(
        root / "index.md",
        (
            "---\ntitle: Home\n---\n\n"
            "Welcome to the safety engineer docs. Quickstart and reference live elsewhere.\n"
        ),
    )
    _write(
        root / "quickstart.md",
        (
            "---\ntitle: Quickstart\n---\n\n"
            "Run your first eval. This page walks through scenarios and adapters.\n"
        ),
    )
    _write(
        root / "concepts" / "taxonomy.md",
        (
            "---\ntitle: Taxonomy\n---\n\n"
            "The taxonomy is the four-layer model: primitives, states, mechanisms, actions. "
            "The taxonomy underpins every detection in the framework. Taxonomy IDs are "
            "immutable across releases.\n"
        ),
    )
    _write(
        root / "concepts" / "scorecard.md",
        (
            "---\ntitle: Scorecard\n---\n\n"
            "The scorecard rolls up severity per detection. It cites the taxonomy where "
            "relevant but is not itself a taxonomy reference.\n"
        ),
    )
    _write(
        root / "reference" / "api.mdx",
        (
            "---\ntitle: API Reference\n---\n\n"
            "API symbols for adapters, judges, and the scorecard. No taxonomy content.\n"
        ),
    )


def _seed_decoys(root: Path) -> None:
    """Lay out a handful of decoy documents alongside the test target.

    BM25 IDF treats a term that appears in every document as a
    stopword (idf <= 0) and floors its contribution near zero. The
    snippet- and refresh-focused tests below build their own
    target document, so we add unrelated decoys here to keep the
    corpus diverse and the search term informative.
    """
    _write(root / "_decoy_a.md", "---\ntitle: Decoy A\n---\n\nApples and oranges.\n")
    _write(root / "_decoy_b.md", "---\ntitle: Decoy B\n---\n\nRivers and mountains.\n")
    _write(root / "_decoy_c.md", "---\ntitle: Decoy C\n---\n\nUnrelated subject matter.\n")


@pytest.fixture
def search(tmp_path: Path) -> BM25Search:
    """A :class:`BM25Search` over the standard seed corpus."""
    _seed_corpus(tmp_path)
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    return BM25Search(indexer)


# ---------------------------------------------------------------------------
# AC1 -- search("taxonomy") surfaces taxonomy docs
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_search_taxonomy_returns_taxonomy_doc_first(search: BM25Search) -> None:
    hits = search.search("taxonomy")

    assert hits, "expected at least one hit for 'taxonomy'"
    assert hits[0].path == "concepts/taxonomy"
    assert hits[0].title == "Taxonomy"
    assert isinstance(hits[0], SearchHit)


@pytest.mark.unit
def test_search_returns_search_hit_instances(search: BM25Search) -> None:
    hits = search.search("scorecard")

    assert all(isinstance(h, SearchHit) for h in hits)
    paths = {h.path for h in hits}
    assert "concepts/scorecard" in paths


# ---------------------------------------------------------------------------
# AC2 -- results sorted by BM25 score descending
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_results_sorted_by_score_descending(search: BM25Search) -> None:
    hits = search.search("taxonomy")

    assert len(hits) >= 2
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)
    # The taxonomy doc mentions "taxonomy" three times; the scorecard
    # doc mentions it twice. The scorecard should rank below taxonomy.
    assert hits[0].path == "concepts/taxonomy"


@pytest.mark.unit
def test_scores_are_strictly_positive_for_matches(search: BM25Search) -> None:
    hits = search.search("taxonomy")

    assert hits
    for hit in hits:
        assert hit.score > 0.0


# ---------------------------------------------------------------------------
# AC3 -- top_k parameter respected
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_top_k_caps_result_count(search: BM25Search) -> None:
    hits = search.search("taxonomy", top_k=1)

    assert len(hits) == 1
    assert hits[0].path == "concepts/taxonomy"


@pytest.mark.unit
def test_top_k_default_is_five(search: BM25Search) -> None:
    """Default ``top_k=5`` -- the seed corpus has fewer matching docs."""
    hits = search.search("taxonomy")

    # Seed corpus has at most 4 docs that mention "taxonomy"; the
    # default ceiling does not artificially cap below that.
    assert len(hits) <= 5


@pytest.mark.unit
@pytest.mark.parametrize("top_k", [0, -1, -100])
def test_non_positive_top_k_returns_empty(search: BM25Search, top_k: int) -> None:
    assert search.search("taxonomy", top_k=top_k) == []


# ---------------------------------------------------------------------------
# AC4 -- empty query returns empty results
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("query", ["", "   ", "\n\t  "])
def test_empty_or_whitespace_query_returns_empty(search: BM25Search, query: str) -> None:
    assert search.search(query) == []


@pytest.mark.unit
def test_punctuation_only_query_returns_empty(search: BM25Search) -> None:
    """``!!!`` tokenises to ``[]`` under the ``\\w+`` pattern."""
    assert search.search("!!! ??? ...") == []


# ---------------------------------------------------------------------------
# AC5 -- query with no matches returns empty results, not an error
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_unmatched_query_returns_empty_list(search: BM25Search) -> None:
    hits = search.search("antidisestablishmentarianism")

    assert hits == []


@pytest.mark.unit
def test_unmatched_query_does_not_raise(search: BM25Search) -> None:
    # No assertion needed beyond "this returns rather than raises".
    search.search("zzz-no-such-term-zzz")


# ---------------------------------------------------------------------------
# AC6 -- snippet includes ~200 chars around the match
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_snippet_contains_query_token(search: BM25Search) -> None:
    hits = search.search("taxonomy")

    assert hits
    assert "taxonomy" in hits[0].snippet.lower()


@pytest.mark.unit
def test_snippet_is_bounded(search: BM25Search) -> None:
    """Snippet is roughly 200 chars + up to 6 chars of ellipsis padding."""
    hits = search.search("taxonomy")

    assert hits
    # 2 * radius (100) + len("...") on each side = 206 max.
    assert len(hits[0].snippet) <= 206


@pytest.mark.unit
def test_snippet_truncates_long_documents(tmp_path: Path) -> None:
    """A long document around a match gets ellipses on both sides."""
    _seed_decoys(tmp_path)
    body = "lorem ipsum " * 200 + "TAXONOMY appears here. " + "dolor sit amet " * 200
    _write(tmp_path / "long.md", f"---\ntitle: Long\n---\n\n{body}\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)

    hits = search.search("taxonomy")

    assert hits
    snippet = hits[0].snippet
    assert snippet.startswith("...")
    assert snippet.endswith("...")
    assert "taxonomy" in snippet.lower()


@pytest.mark.unit
def test_snippet_short_document_no_ellipsis(tmp_path: Path) -> None:
    _seed_decoys(tmp_path)
    _write(tmp_path / "tiny.md", "---\ntitle: Tiny\n---\n\nA short taxonomy mention.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)

    hits = search.search("taxonomy")

    assert hits
    assert hits[0].snippet == "A short taxonomy mention."


@pytest.mark.unit
def test_snippet_collapses_whitespace(tmp_path: Path) -> None:
    """Newlines and runs of spaces collapse to single spaces in the snippet."""
    _seed_decoys(tmp_path)
    _write(
        tmp_path / "messy.md",
        "---\ntitle: Messy\n---\n\nFirst   line.\n\n\nSecond taxonomy line.\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)

    hits = search.search("taxonomy")

    assert hits
    # No consecutive whitespace in the snippet.
    assert "  " not in hits[0].snippet
    assert "\n" not in hits[0].snippet


@pytest.mark.unit
def test_snippet_falls_back_to_document_head_when_no_token_in_body(tmp_path: Path) -> None:
    """A title-driven hit gets the head of the body as its snippet."""
    # The body never mentions "taxonomy"; the title does. BM25 builds
    # over body content only, so this query produces zero hits in our
    # implementation -- but if a future tweak indexes titles too, the
    # snippet helper still has to behave. Test the helper path directly
    # by querying for a token present only at the document tail.
    _seed_decoys(tmp_path)
    body = "Word " * 300 + " specialterm"
    _write(tmp_path / "doc.md", f"---\ntitle: Doc\n---\n\n{body}\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)

    hits = search.search("specialterm")

    assert hits
    snippet = hits[0].snippet
    # ``specialterm`` is at the tail; the snippet window is centred on
    # it, so the start is truncated (ellipsis) and the end runs to
    # the literal end of the doc (no trailing ellipsis).
    assert "specialterm" in snippet
    assert snippet.startswith("...")


# ---------------------------------------------------------------------------
# AC8 -- refresh() rebuilds the BM25 index after content updates
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_refresh_picks_up_new_documents(tmp_path: Path) -> None:
    _seed_decoys(tmp_path)
    _write(tmp_path / "first.md", "---\ntitle: First\n---\n\nNo special tokens here.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)
    assert search.search("taxonomy") == []

    _write(tmp_path / "added.md", "---\ntitle: Added\n---\n\nThe taxonomy doc.\n")
    indexer.reindex()
    search.refresh()

    hits = search.search("taxonomy")
    assert hits
    assert hits[0].path == "added"


@pytest.mark.unit
def test_refresh_drops_removed_documents(tmp_path: Path) -> None:
    _seed_decoys(tmp_path)
    page = _write(tmp_path / "tax.md", "---\ntitle: Tax\n---\n\nTaxonomy is here.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)
    assert search.search("taxonomy")

    page.unlink()
    indexer.reindex()
    search.refresh()

    assert search.search("taxonomy") == []


@pytest.mark.unit
def test_refresh_reflects_modified_content(tmp_path: Path) -> None:
    _seed_decoys(tmp_path)
    page = _write(tmp_path / "page.md", "---\ntitle: Page\n---\n\nOriginal body, no match.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    search = BM25Search(indexer)
    assert search.search("taxonomy") == []

    page.write_text(
        "---\ntitle: Page\n---\n\nUpdated body now mentions taxonomy.\n",
        encoding="utf-8",
    )
    # Bump mtime so the indexer notices on filesystems with second-level mtime.
    future = time.time() + 2
    os.utime(page, (future, future))
    indexer.reindex()
    search.refresh()

    hits = search.search("taxonomy")
    assert hits
    assert hits[0].path == "page"


# ---------------------------------------------------------------------------
# Empty / pathological corpus edge cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_empty_indexer_produces_search_with_no_hits(tmp_path: Path) -> None:
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    search = BM25Search(indexer)

    assert search.document_count == 0
    assert search.search("anything") == []


@pytest.mark.unit
def test_document_count_matches_indexer(search: BM25Search) -> None:
    assert search.document_count == 5


@pytest.mark.unit
def test_search_hit_is_immutable(search: BM25Search) -> None:
    hits = search.search("taxonomy")
    assert hits

    with pytest.raises(ValueError):
        hits[0].path = "mutated"  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.unit
def test_query_tokenization_is_case_insensitive(search: BM25Search) -> None:
    lower_hits = search.search("taxonomy")
    upper_hits = search.search("TAXONOMY")
    mixed_hits = search.search("Taxonomy")

    lower_paths = [h.path for h in lower_hits]
    upper_paths = [h.path for h in upper_hits]
    mixed_paths = [h.path for h in mixed_hits]

    assert lower_paths == upper_paths == mixed_paths


@pytest.mark.unit
def test_multi_token_query_ranks_intersection_higher(search: BM25Search) -> None:
    """A query for two tokens that both appear in one doc ranks it first."""
    hits = search.search("scorecard severity")

    assert hits
    assert hits[0].path == "concepts/scorecard"


# ---------------------------------------------------------------------------
# Integration: real docs-site corpus
# ---------------------------------------------------------------------------

# Path from this test file (``apps/docs-mcp/tests/test_search.py``) up to
# the actual docs-site content directory. Same anchor as ``test_indexer``
# so both integration tests skip together when the docs-site tree is
# not part of a sparse checkout.
_REAL_DOCS_ROOT = (
    Path(__file__).resolve().parent.parent.parent / "docs-site" / "src" / "content" / "docs"
)


@pytest.mark.integration
@pytest.mark.skipif(
    not _REAL_DOCS_ROOT.exists(),
    reason="docs-site content tree not present (typical in a sparse checkout).",
)
def test_real_docs_corpus_taxonomy_query() -> None:
    """Smoke-test against the actual docs-site content tree.

    Validates that BM25 ranking over the real Starlight markdown body
    surfaces the taxonomy pages for a ``taxonomy`` query. The taxonomy
    walkthrough lives at ``concepts/taxonomy``; depending on term
    density across siblings (e.g. ``research/paper`` mentions taxonomy
    densely), it may not strictly rank first. We assert it is in the
    top hits and that the ranking is non-trivial.
    """
    indexer = ContentIndexer(_REAL_DOCS_ROOT)
    indexer.reindex()
    search = BM25Search(indexer)

    hits = search.search("taxonomy", top_k=5)

    assert hits, "real docs corpus produced no hits for 'taxonomy'"
    paths = [h.path for h in hits]
    assert "concepts/taxonomy" in paths
    # Top hit has a real positive score and a snippet that mentions
    # the queried term. Both are baseline expectations of any
    # functioning BM25 search over a corpus that contains the term.
    assert hits[0].score > 0.0
    assert "taxonomy" in hits[0].snippet.lower()


# ---------------------------------------------------------------------------
# Module-private helpers: branches not reachable from the public API in
# normal operation but still part of the contract (defensive guards).
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_snippet_empty_content_returns_empty_string() -> None:
    assert _build_snippet("", ["taxonomy"]) == ""
    assert _build_snippet("   \n\t  ", ["taxonomy"]) == ""


@pytest.mark.unit
def test_build_snippet_falls_back_to_head_when_token_not_in_body() -> None:
    """No query token appears in the body; return the head + ellipsis."""
    body = "alpha beta gamma " * 50  # ~850 chars, zero "taxonomy" matches
    snippet = _build_snippet(body, ["taxonomy"])

    assert snippet.endswith("...")
    assert "taxonomy" not in snippet


@pytest.mark.unit
def test_build_snippet_short_body_no_match_returns_body_unchanged() -> None:
    """Body shorter than the fallback length and no token match -> raw body."""
    snippet = _build_snippet("just a short body", ["taxonomy"])

    assert snippet == "just a short body"


@pytest.mark.unit
def test_first_token_index_skips_empty_tokens() -> None:
    """Empty query tokens (defensive) are skipped without raising."""
    assert _first_token_index("hello taxonomy", ["", "taxonomy"]) == 6
    assert _first_token_index("hello world", [""]) is None


@pytest.mark.unit
def test_refresh_skips_paths_that_disappear_mid_walk(tmp_path: Path) -> None:
    """``ContentIndexer.get`` returning ``None`` mid-refresh is non-fatal.

    Simulated by stubbing the indexer with one that lists more paths
    than it can resolve. Exercises the defensive ``if doc is None``
    branch in :meth:`BM25Search.refresh`.
    """

    class _PartialIndexer:
        def all_paths(self) -> list[str]:
            return ["present", "missing"]

        def get(self, path: str) -> DocumentContent | None:
            if path == "missing":
                return None
            return DocumentContent(
                path="present",
                title="Present",
                content="hello taxonomy world",
                last_modified=datetime.now(UTC),
            )

    search = BM25Search(_PartialIndexer())  # type: ignore[arg-type]

    assert search.document_count == 1
    # Single-doc corpus drives BM25 IDF non-positive; the call still
    # has to return without raising. The branch under test is the
    # ``doc is None`` skip during refresh, exercised by construction.
    hits = search.search("taxonomy")
    assert hits == []
