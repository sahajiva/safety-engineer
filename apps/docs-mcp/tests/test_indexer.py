# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety_toolkit_docs_mcp.content_indexer``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
docs-mcp/02-content-indexer.md`` §5):

* AC1 -- ``ContentIndexer.reindex()`` returns the number of documents.
* AC2 -- All ``*.md`` and ``*.mdx`` files are indexed.
* AC3 -- Paths stripped of extension and root prefix.
* AC4 -- YAML front-matter parses correctly.
* AC5 -- Files without front-matter still index (with empty dict).
* AC6 -- ``get(path)`` returns the document or ``None``.
* AC7 -- Re-indexing replaces stale entries.
* AC8 -- Coverage >=85% on ``content_indexer.py`` (orchestrator brief
  elevates to >=90%; ``--cov-fail-under=90`` enforces that).
* AC9 -- Type-check passes (``pyright`` strict).

Plus the orchestrator brief's explicit additions:

* Empty content root indexes successfully (count 0, no error).
* Missing content root raises ``ConfigError`` with ``error_code="E1008"``.
* Malformed front-matter raises ``ConfigError``.
* Title resolution precedence (front-matter -> first H1 -> stem).
* MTime-based incremental refresh picks up modified files.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

import pytest

from safety_toolkit_docs_mcp import ContentIndexer, DocumentContent
from sahajiva.safety_toolkit.core import ConfigError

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

    Three .md files + one .mdx, mixing flat and nested directories, with
    and without front-matter, so a single fixture exercises AC1-6 at
    once.
    """
    _write(
        root / "index.md",
        "---\ntitle: Home\n---\n\nWelcome to the docs.\n",
    )
    _write(
        root / "quickstart.md",
        (
            "---\ntitle: Quickstart\n"
            "sidebar:\n  label: Get started\n  order: 1\n---\n\n"
            "Run your first eval.\n"
        ),
    )
    _write(
        root / "concepts" / "taxonomy.md",
        "---\ntitle: Taxonomy\ndescription: Four-layer model.\n---\n\nL1 to L4.\n",
    )
    _write(
        root / "reference" / "api.mdx",
        "---\ntitle: API Reference\nsidebar_label: API\n---\n\n# API Reference\n\nThe API.\n",
    )


# ---------------------------------------------------------------------------
# AC1 + AC2 -- reindex returns count; all .md and .mdx files indexed
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_reindex_returns_document_count(tmp_path: Path) -> None:
    _seed_corpus(tmp_path)
    indexer = ContentIndexer(tmp_path)

    count = indexer.reindex()

    assert count == 4
    assert indexer.count == 4


@pytest.mark.unit
def test_md_and_mdx_both_indexed(tmp_path: Path) -> None:
    _seed_corpus(tmp_path)
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    paths = indexer.all_paths()

    assert "index" in paths
    assert "quickstart" in paths
    assert "concepts/taxonomy" in paths
    assert "reference/api" in paths


@pytest.mark.unit
def test_uppercase_extensions_indexed(tmp_path: Path) -> None:
    """``.MD`` (uppercase) is treated as markdown -- macOS users sometimes save these."""
    _write(tmp_path / "shouty.MD", "# Loud\n")
    indexer = ContentIndexer(tmp_path)

    indexer.reindex()

    assert indexer.get("shouty") is not None


@pytest.mark.unit
def test_non_markdown_files_ignored(tmp_path: Path) -> None:
    _write(tmp_path / "notes.txt", "ignore me")
    _write(tmp_path / "config.yml", "key: value")
    _write(tmp_path / "page.md", "# Page\n")
    indexer = ContentIndexer(tmp_path)

    count = indexer.reindex()

    assert count == 1
    assert indexer.all_paths() == ["page"]


# ---------------------------------------------------------------------------
# AC3 -- paths stripped of extension and root prefix
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_route_strips_extension_and_root_prefix(tmp_path: Path) -> None:
    _write(tmp_path / "concepts" / "taxonomy.md", "# T\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("concepts/taxonomy")

    assert doc is not None
    assert doc.path == "concepts/taxonomy"


@pytest.mark.unit
def test_route_is_posix_style(tmp_path: Path) -> None:
    """Route keys use forward slashes regardless of host OS."""
    _write(tmp_path / "a" / "b" / "c.md", "# c\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    assert indexer.get("a/b/c") is not None


# ---------------------------------------------------------------------------
# AC4 -- front-matter parsing
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_frontmatter_parsed_into_dict(tmp_path: Path) -> None:
    _write(
        tmp_path / "page.md",
        "---\ntitle: Page\ntags:\n  - safety\n  - eval\n---\n\nBody.\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.frontmatter["title"] == "Page"
    assert doc.frontmatter["tags"] == ["safety", "eval"]


@pytest.mark.unit
def test_starlight_nested_sidebar_label_extracted(tmp_path: Path) -> None:
    _write(
        tmp_path / "page.md",
        "---\ntitle: Page\nsidebar:\n  label: My Label\n---\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.sidebar_label == "My Label"


@pytest.mark.unit
def test_flat_sidebar_label_extracted(tmp_path: Path) -> None:
    _write(
        tmp_path / "page.md",
        "---\ntitle: Page\nsidebar_label: Flat Label\n---\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.sidebar_label == "Flat Label"


@pytest.mark.unit
def test_non_string_sidebar_label_ignored(tmp_path: Path) -> None:
    _write(
        tmp_path / "page.md",
        "---\ntitle: Page\nsidebar_label: 42\n---\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.sidebar_label is None


@pytest.mark.unit
def test_body_stripped_of_frontmatter_fence(tmp_path: Path) -> None:
    _write(
        tmp_path / "page.md",
        "---\ntitle: Page\n---\n\nFirst real line.\n",
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert "title:" not in doc.content
    assert doc.content.startswith("\nFirst real line.")


@pytest.mark.unit
def test_crlf_frontmatter_fence(tmp_path: Path) -> None:
    """Windows-edited markdown (CRLF) still parses correctly."""
    body = "---\r\ntitle: Page\r\n---\r\n\r\nBody.\r\n"
    (tmp_path / "page.md").write_text(body, encoding="utf-8")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.frontmatter["title"] == "Page"


@pytest.mark.unit
def test_malformed_yaml_frontmatter_raises_config_error(tmp_path: Path) -> None:
    _write(
        tmp_path / "broken.md",
        "---\ntitle: Page\n  bad: : :\n---\n\nBody.\n",
    )
    indexer = ContentIndexer(tmp_path)

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"
    assert "broken.md" in str(exc.value)


@pytest.mark.unit
def test_non_mapping_frontmatter_raises_config_error(tmp_path: Path) -> None:
    _write(
        tmp_path / "list.md",
        "---\n- not a mapping\n- still not\n---\n\nBody.\n",
    )
    indexer = ContentIndexer(tmp_path)

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"


@pytest.mark.unit
def test_non_string_frontmatter_key_raises_config_error(tmp_path: Path) -> None:
    """``42: title`` would round-trip via yaml.safe_load with an int key."""
    _write(
        tmp_path / "page.md",
        "---\n42: not-a-string-key\ntitle: P\n---\n",
    )
    indexer = ContentIndexer(tmp_path)

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"


# ---------------------------------------------------------------------------
# AC5 -- documents without front-matter still indexed (empty dict)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_document_without_frontmatter_indexed(tmp_path: Path) -> None:
    _write(tmp_path / "raw.md", "# Just A Heading\n\nNo front-matter here.\n")
    indexer = ContentIndexer(tmp_path)

    indexer.reindex()
    doc = indexer.get("raw")

    assert doc is not None
    assert doc.frontmatter == {}
    assert doc.sidebar_label is None
    assert doc.content == "# Just A Heading\n\nNo front-matter here.\n"


@pytest.mark.unit
def test_empty_frontmatter_fence_treated_as_empty_dict(tmp_path: Path) -> None:
    _write(tmp_path / "page.md", "---\n---\n\nBody.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.frontmatter == {}


# ---------------------------------------------------------------------------
# Title resolution precedence
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_title_from_frontmatter(tmp_path: Path) -> None:
    _write(tmp_path / "page.md", "---\ntitle: From Frontmatter\n---\n\n# H1 Heading\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.title == "From Frontmatter"


@pytest.mark.unit
def test_title_falls_back_to_first_h1(tmp_path: Path) -> None:
    _write(tmp_path / "page.md", "# H1 Heading\n\n## Sub\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.title == "H1 Heading"


@pytest.mark.unit
def test_title_falls_back_to_stem(tmp_path: Path) -> None:
    _write(tmp_path / "page-stem.md", "Just body, no heading, no front-matter.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page-stem")

    assert doc is not None
    assert doc.title == "page-stem"


@pytest.mark.unit
def test_blank_frontmatter_title_falls_back(tmp_path: Path) -> None:
    """``title: "   "`` should not satisfy the front-matter branch."""
    _write(
        tmp_path / "page.md",
        '---\ntitle: "   "\n---\n\n# Real Title\n',
    )
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.title == "Real Title"


@pytest.mark.unit
def test_non_string_frontmatter_title_falls_back(tmp_path: Path) -> None:
    _write(tmp_path / "page.md", "---\ntitle: 42\n---\n\n# Real Title\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("page")

    assert doc is not None
    assert doc.title == "Real Title"


# ---------------------------------------------------------------------------
# AC6 -- get(path) returns the doc or None
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_returns_document_for_known_path(tmp_path: Path) -> None:
    _write(tmp_path / "known.md", "---\ntitle: Known\n---\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    doc = indexer.get("known")

    assert isinstance(doc, DocumentContent)
    assert doc.title == "Known"


@pytest.mark.unit
def test_get_returns_none_for_unknown_path(tmp_path: Path) -> None:
    _write(tmp_path / "known.md", "# K\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    assert indexer.get("does-not-exist") is None
    assert indexer.get("known/with/extra/segments") is None


# ---------------------------------------------------------------------------
# AC7 -- re-indexing refreshes stale entries
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_reindex_refreshes_modified_file(tmp_path: Path) -> None:
    page = _write(tmp_path / "page.md", "---\ntitle: Old\n---\n\nOld body.\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    assert indexer.get("page") is not None
    first = indexer.get("page")
    assert first is not None
    assert first.title == "Old"

    # Bump mtime forward two seconds so the indexer always sees a
    # fresh stat regardless of filesystem mtime granularity (HFS+ on
    # macOS rounds to whole seconds).
    page.write_text("---\ntitle: New\n---\n\nNew body.\n", encoding="utf-8")
    future = time.time() + 2
    os.utime(page, (future, future))

    indexer.reindex()
    second = indexer.get("page")

    assert second is not None
    assert second.title == "New"
    assert "New body." in second.content
    assert second.last_modified > first.last_modified


@pytest.mark.unit
def test_reindex_drops_deleted_files(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.md", "# A\n")
    _write(tmp_path / "b.md", "# B\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    assert indexer.count == 2

    a.unlink()
    indexer.reindex()

    assert indexer.count == 1
    assert indexer.get("a") is None
    assert indexer.get("b") is not None


@pytest.mark.unit
def test_reindex_picks_up_new_files(tmp_path: Path) -> None:
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    assert indexer.count == 0

    _write(tmp_path / "fresh.md", "# Fresh\n")
    indexer.reindex()

    assert indexer.count == 1
    assert indexer.get("fresh") is not None


# ---------------------------------------------------------------------------
# Empty / missing content root edge cases (orchestrator brief)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_empty_content_root_returns_zero(tmp_path: Path) -> None:
    indexer = ContentIndexer(tmp_path)

    count = indexer.reindex()

    assert count == 0
    assert indexer.count == 0
    assert indexer.all_paths() == []
    assert indexer.last_indexed_at is not None


@pytest.mark.unit
def test_missing_content_root_raises_config_error(tmp_path: Path) -> None:
    indexer = ContentIndexer(tmp_path / "does-not-exist")

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"
    assert "does not exist" in str(exc.value)


@pytest.mark.unit
def test_content_root_pointing_at_file_raises_config_error(tmp_path: Path) -> None:
    not_a_dir = _write(tmp_path / "file.md", "# F\n")
    indexer = ContentIndexer(not_a_dir)

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"
    assert "not a directory" in str(exc.value)


# ---------------------------------------------------------------------------
# Misc invariants
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_last_indexed_at_set_after_reindex(tmp_path: Path) -> None:
    indexer = ContentIndexer(tmp_path)
    assert indexer.last_indexed_at is None

    indexer.reindex()

    assert isinstance(indexer.last_indexed_at, datetime)


@pytest.mark.unit
def test_document_content_is_immutable(tmp_path: Path) -> None:
    _write(tmp_path / "page.md", "---\ntitle: P\n---\n")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    doc = indexer.get("page")
    assert doc is not None

    with pytest.raises(ValueError):
        doc.title = "Mutated"  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.unit
def test_relative_content_root_resolves_to_real_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A relative ``content_root`` is resolved at reindex time, not __init__ time."""
    _write(tmp_path / "docs" / "page.md", "# P\n")
    monkeypatch.chdir(tmp_path)
    indexer = ContentIndexer(Path("docs"))

    indexer.reindex()

    assert indexer.get("page") is not None


@pytest.mark.unit
def test_unreadable_file_surfaces_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = _write(tmp_path / "page.md", "# P\n")
    indexer = ContentIndexer(tmp_path)

    real_read_text = Path.read_text

    def _boom(self: Path, *args: object, **kwargs: object) -> str:
        if self == page:
            raise OSError("simulated read failure")
        return real_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", _boom)

    with pytest.raises(ConfigError) as exc:
        indexer.reindex()

    assert exc.value.error_code == "E1008"
    assert "Failed to read" in str(exc.value)


# ---------------------------------------------------------------------------
# Integration: real docs-site corpus
# ---------------------------------------------------------------------------

# Path from this test file (``apps/docs-mcp/tests/test_indexer.py``) up to
# the actual docs-site content directory. Resolved at module load so the
# integration test has a stable absolute path regardless of pytest's
# rootdir behaviour.
_REAL_DOCS_ROOT = (
    Path(__file__).resolve().parent.parent.parent / "docs-site" / "src" / "content" / "docs"
)


@pytest.mark.integration
@pytest.mark.skipif(
    not _REAL_DOCS_ROOT.exists(),
    reason="docs-site content tree not present (typical in a sparse checkout).",
)
def test_indexes_real_docs_site_corpus() -> None:
    """Smoke-test against the actual docs-site content tree.

    This validates that the indexer survives the real frontmatter
    shapes the Starlight docs use (nested ``hero``, ``sidebar``, etc.)
    rather than only the synthetic fixtures above. Marked as
    ``integration`` so the unit-test fast path stays hermetic.
    """
    indexer = ContentIndexer(_REAL_DOCS_ROOT)
    count = indexer.reindex()

    assert count > 0
    paths = indexer.all_paths()
    assert "index" in paths
    assert "start/adversarial/quickstart" in paths

    taxonomy = indexer.get("concepts/taxonomy")
    assert taxonomy is not None
    assert taxonomy.path == "concepts/taxonomy"
    assert taxonomy.title == "Taxonomy"
    assert taxonomy.frontmatter["title"] == "Taxonomy"
    assert taxonomy.last_modified is not None
