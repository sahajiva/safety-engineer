# SPDX-License-Identifier: Apache-2.0
"""The committed taxonomy ID pages match what the registry YAML generates."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from scripts.gen_taxonomy_docs import DATA_DIR, OUT_DIR, PAGES, render_all, write_all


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


def test_every_bundled_id_has_one_heading() -> None:
    pages = render_all()
    for page in PAGES:
        entries = yaml.safe_load((DATA_DIR / page.source).read_text(encoding="utf-8"))
        codes = sorted(str(entry["code"]) for entry in entries)
        text = pages[f"{page.slug}.md"]
        assert sorted(re.findall(r"^### (\S+)$", text, re.MULTILINE)) == codes


def test_every_link_points_at_a_generated_heading() -> None:
    pages = render_all()
    anchors = {
        f"/reference/taxonomy/{name.removesuffix('.md')}/#{code.lower()}"
        for name, text in pages.items()
        for code in re.findall(r"^### (\S+)$", text, re.MULTILINE)
    }
    links = {
        link
        for text in pages.values()
        for link in re.findall(r"\]\((/reference/taxonomy/[^)]*#[^)]*)\)", text)
    }
    assert links
    assert links <= anchors
