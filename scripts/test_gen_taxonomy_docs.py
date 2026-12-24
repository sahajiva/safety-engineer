# SPDX-License-Identifier: Apache-2.0
"""The committed taxonomy ID pages match what the registry YAML generates."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

import yaml

from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.scorecard import describe_codes
from scripts.code_renames import renames
from scripts.gen_taxonomy_docs import (
    DATA_DIR,
    OUT_DIR,
    PAGES,
    Page,
    _group,
    render_all,
    write_all,
)


def test_committed_pages_match_the_registry(tmp_path: Path) -> None:
    write_all(tmp_path)
    generated = sorted(p.name for p in tmp_path.iterdir())
    committed = sorted(p.name for p in OUT_DIR.iterdir())
    assert committed == generated
    stale = [
        name
        for name in generated
        if (tmp_path / name).read_text(encoding="utf-8")
        != (OUT_DIR / name).read_text(encoding="utf-8")
    ]
    assert stale == [], (
        f"{stale} differ from the registry YAML; run "
        "`uv run python scripts/gen_taxonomy_docs.py` and commit the result"
    )


def test_output_is_deterministic() -> None:
    assert render_all() == render_all()


_HEADING = re.compile(r"^### (\S+)(?: (.+?))? \{#([a-z0-9-]+)\}$", re.MULTILINE)


def _entries(page: Page) -> list[dict[str, object]]:
    return yaml.safe_load((DATA_DIR / page.source).read_text(encoding="utf-8"))


def test_every_bundled_id_has_one_heading_named_id_then_name() -> None:
    pages = render_all()
    for page in PAGES:
        entries = _entries(page)
        headings = _HEADING.findall(pages[f"{page.slug}.md"])
        assert sorted(code for code, _, _ in headings) == sorted(
            str(e["code"]) for e in entries
        )
        names = {
            str(e["code"]): " ".join(str(e["display_name"]).split()) for e in entries
        }
        for code, name, anchor in headings:
            # The anchor is the one the registry's source_doc_url values use.
            assert anchor == code.lower()
            assert name in ("", names[code])


def test_every_id_is_in_the_right_hand_index() -> None:
    """Each ID is an h3 under an h2, and the pages list h2 and h3 in the TOC."""
    for page in PAGES:
        text = render_all()[f"{page.slug}.md"]
        assert "tableOfContents:\n  minHeadingLevel: 2\n  maxHeadingLevel: 3\n" in text
        first_h2 = text.index("\n## ")
        assert text.index("\n### ") > first_h2


def test_pages_have_no_tables() -> None:
    for text in render_all().values():
        assert not re.search(r"^\|.*\|$", text, re.MULTILINE)


def test_groups_come_from_the_registry() -> None:
    pages = render_all()
    assert re.findall(r"^## (.+)$", pages["l4-advisory.md"], re.MULTILINE) == [
        "Actions",
        "Strategies",
        "Positive actions",
    ]
    l2 = re.findall(r"^## (.+)$", pages["l2.md"], re.MULTILINE)
    assert l2[-1] == "Depletive states"
    assert len(l2) > 2


def test_entries_link_to_parents_and_children() -> None:
    text = render_all()["l2.md"]
    block = text[text.index("### C39 ") :]
    block = block[: block.index("\n### ")]
    assert "**Formula:**" in block
    assert "](../l1/#power)" in block
    assert "**Actions that target it:**" in block
    assert "](../l4-tool-calling/#tcl01)" in block


def test_code_renames_page_lists_every_retired_code_once() -> None:
    listed = re.findall(
        r"^- `(\w+)` is now \[`(\w+)`\]", render_all()["code-renames.md"], re.MULTILINE
    )
    assert dict(listed) == renames()
    assert len(listed) == len(renames())


def test_renames_match_the_aliases_in_the_registry() -> None:
    aliases = {
        alias: str(entry["code"])
        for page in PAGES
        for entry in _entries(page)
        for alias in cast("list[str]", entry.get("aliases", []))
    }
    assert aliases == renames()


def test_every_link_points_at_a_generated_heading() -> None:
    pages = render_all()
    anchors = {
        f"../{name.removesuffix('.md')}/#{anchor}"
        for name, text in pages.items()
        for _, _, anchor in _HEADING.findall(text)
    }
    links = {
        link
        for text in pages.values()
        for link in re.findall(r"\]\((\.\./[^)]*#[^)]*)\)", text)
    }
    assert links
    assert links <= anchors


def test_reports_use_the_groups_of_these_pages() -> None:
    """Report headings add the domain to the L4 groups; the rest is the same."""
    install_registry(InMemoryBackend.from_bundled())
    for page in PAGES:
        for entry in _entries(page):
            code = str(entry["code"])
            group = describe_codes([code])[code].group
            if page.slug.startswith("l4-"):
                domain = page.title.removeprefix("L4 ").capitalize()
                assert group == f"{domain} {_group(page, entry).lower()}"
            else:
                assert group == _group(page, entry)
