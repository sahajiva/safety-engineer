# SPDX-License-Identifier: Apache-2.0

"""Config-snippet syntax tests.

The README in this package and ``apps/docs-site/src/content/docs/
community/connect-via-mcp.md`` both ship JSON config snippets for
Claude Desktop, Cursor, and Continue. If those snippets ever drift
out of JSON-valid shape -- a stray trailing comma, an unclosed brace,
a Markdown fence eating part of the body -- the user-visible failure
mode is "the docs MCP server doesn't work" with no obvious error,
which is the worst possible launch impression per the spec's §8
notes.

This module:

* Extracts every fenced ``json`` block from the README + the
  community page.
* Asserts each parses with ``json.loads``.
* Asserts every URL in a snippet on either surface is the ``/mcp/``
  endpoint of a locally run server. There is no hosted endpoint yet.

The tests are pure-Python file reads -- no MCP runtime, no network,
no fixtures. They are the cheapest guard available against a copy-
paste regression.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

# Fenced ``json`` blocks. ``re.DOTALL`` lets the body span newlines;
# the lazy quantifier prevents the regex from gluing two adjacent
# fences together when a file ships multiple back-to-back. The
# leading-whitespace allowance covers indented fences that ship inside
# numbered-list steps in the docs-site community page.
_JSON_FENCE = re.compile(r"^[ \t]*```json\s*\n(.*?)\n[ \t]*```", re.DOTALL | re.MULTILINE)

# The MCP endpoint of a server run locally with the default port. The
# transport is mounted under ``/mcp/``; the server root answers 404.
_EXPECTED_ENDPOINT = "http://127.0.0.1:8080/mcp/"


def _repo_root() -> Path:
    """Walk up from this test file to the repo root.

    Tests live at ``apps/docs-mcp/tests/<file>``; the repo root is
    three parents up. Survives both an in-tree checkout and the
    worktree layout under ``.claude/worktrees/<branch>/``.
    """
    here = Path(__file__).resolve()
    return here.parents[3]


def _readme_path() -> Path:
    """Absolute path to the docs-mcp README."""
    return _repo_root() / "apps" / "docs-mcp" / "README.md"


def _community_page_path() -> Path:
    """Absolute path to the docs-site community Connect-via-MCP page."""
    return (
        _repo_root()
        / "apps"
        / "docs-site"
        / "src"
        / "content"
        / "docs"
        / "community"
        / "connect-via-mcp.md"
    )


def _extract_json_blocks(markdown: str) -> list[str]:
    """Return every fenced ``json`` block body in ``markdown``."""
    return _JSON_FENCE.findall(markdown)


def _read_markdown(path: Path) -> str:
    if not path.exists():  # pragma: no cover - layout safety check
        pytest.skip(f"Required markdown file not present at {path}.")
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# README snippets are syntactically valid JSON.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_readme_json_blocks_parse() -> None:
    """Every fenced ``json`` block in the README is valid JSON."""
    blocks = _extract_json_blocks(_read_markdown(_readme_path()))
    assert blocks, "README must ship at least one ```json``` config snippet."
    for index, body in enumerate(blocks):
        try:
            json.loads(body)
        except json.JSONDecodeError as exc:  # pragma: no cover - failure path
            pytest.fail(f"README ```json``` block #{index} did not parse: {exc}\n{body}")


@pytest.mark.unit
def test_community_page_json_blocks_parse() -> None:
    """Every fenced ``json`` block in the community page is valid JSON."""
    blocks = _extract_json_blocks(_read_markdown(_community_page_path()))
    assert blocks, "Community page must ship at least one ```json``` config snippet."
    for index, body in enumerate(blocks):
        try:
            json.loads(body)
        except json.JSONDecodeError as exc:  # pragma: no cover - failure path
            pytest.fail(
                f"connect-via-mcp.md ```json``` block #{index} did not parse: {exc}\n{body}",
            )


# ---------------------------------------------------------------------------
# Every URL a client is told to use is the MCP endpoint, not the server root.
# ---------------------------------------------------------------------------


def _collect_urls(payload: Any) -> list[str]:
    """Walk ``payload`` and gather every ``http(s)`` string, wherever it sits."""
    if isinstance(payload, str):
        return [payload] if payload.startswith(("http://", "https://")) else []
    if isinstance(payload, dict):
        values: list[Any] = list(cast("dict[Any, Any]", payload).values())
    elif isinstance(payload, list):
        values = cast("list[Any]", payload)
    else:
        return []
    return [url for value in values for url in _collect_urls(value)]


@pytest.mark.parametrize("path_of", [_readme_path, _community_page_path])
@pytest.mark.unit
def test_connect_snippets_use_the_mcp_path(path_of: Callable[[], Path]) -> None:
    urls = [
        url
        for body in _extract_json_blocks(_read_markdown(path_of()))
        for url in _collect_urls(json.loads(body))
    ]
    assert urls, "expected at least one connect snippet with a URL"
    assert set(urls) == {_EXPECTED_ENDPOINT}


# ---------------------------------------------------------------------------
# Each surface ships dedicated Claude Desktop / Cursor / Continue snippets.
# ---------------------------------------------------------------------------


def _surface_advertises_client(markdown: str, client_heading: str) -> bool:
    """Return True if ``markdown`` has a section header naming ``client_heading``.

    Both README and community page use Markdown headings (``###`` or
    ``##``) for each client name. A simple substring check after
    stripping leading ``#`` and whitespace is enough -- we are not
    parsing the document structure, just verifying the section
    survives a future edit.
    """
    for line in markdown.splitlines():
        stripped = line.lstrip("# ").strip()
        if stripped.lower() == client_heading.lower():
            return True
    return False


@pytest.mark.parametrize(
    "client_heading",
    ["Claude Desktop", "Cursor", "Continue"],
)
@pytest.mark.unit
def test_readme_covers_all_three_clients(client_heading: str) -> None:
    """README has a dedicated section per supported MCP client."""
    text = _read_markdown(_readme_path())
    assert _surface_advertises_client(text, client_heading), (
        f"README missing a section for {client_heading!r}."
    )


@pytest.mark.parametrize(
    "client_heading",
    ["Claude Desktop", "Cursor", "Continue"],
)
@pytest.mark.unit
def test_community_page_covers_all_three_clients(client_heading: str) -> None:
    """Community page has a dedicated section per supported MCP client."""
    text = _read_markdown(_community_page_path())
    assert _surface_advertises_client(text, client_heading), (
        f"connect-via-mcp.md missing a section for {client_heading!r}."
    )
