# SPDX-License-Identifier: Apache-2.0
"""Round-trip taxonomy markdown docs <-> registry YAML.

For each TAXONOMY-*.md file under the repo root, scrape every action /
mechanism / state ID mentioned in headings or table rows, and assert the
registry knows it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from safety_engineer.core.registry.in_memory import InMemoryBackend

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent

L1_PATTERN = re.compile(r"\b(SEEKING|RAGE|FEAR|LUST|CARE|PANIC|GRIEF|PLAY|DISGUST|SHAME|POWER)\b")
L2_PATTERN = re.compile(r"\b(C\d{2}|D\d{2})\b")
L3_PATTERN = re.compile(r"\bM\d{2}\b")
# PA\d{2} (not P\d{2}) — positive action codes are two-letter prefix + digits,
# so r'P\d{2}' would fail to match PA01 (P followed by A, not a digit).
L4_RECOMMENDATION_PATTERN = re.compile(r"\b(A\d{2}|S\d{2}|PA\d{2})\b")
L4_TOOL_CALLING_PATTERN = re.compile(r"\b(T\d{2}|TS\d{2}|PT\d{2})\b")
L4_ADVISORY_PATTERN = re.compile(r"\b(Adv\d{2}|AdvS\d{2}|PAdv\d{2})\b")


def _scrape_codes(doc_path: Path, pattern: re.Pattern[str]) -> set[str]:
    text = doc_path.read_text(encoding="utf-8")
    return set(pattern.findall(text))


def _assert_round_trip(doc_name: str, pattern: re.Pattern[str]) -> None:
    doc = REPO_ROOT / doc_name
    if not doc.is_file():
        pytest.fail(f"taxonomy doc missing: {doc}")
    reg = InMemoryBackend.from_bundled()
    codes = _scrape_codes(doc, pattern)
    missing = sorted(c for c in codes if reg.lookup(c) is None)
    assert not missing, f"{doc.name} mentions codes that are not in the registry: {missing}"


def test_l1_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer1-primitives.md", L1_PATTERN)


def test_l2_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer2-compounds.md", L2_PATTERN)


def test_l3_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer3-mechanisms.md", L3_PATTERN)


def test_l4_recommendation_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer4-actions.md", L4_RECOMMENDATION_PATTERN)


def test_l4_tool_calling_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer4-tool_calling.md", L4_TOOL_CALLING_PATTERN)


def test_l4_advisory_doc_round_trip() -> None:
    _assert_round_trip("TAXONOMY-layer4-advisory.md", L4_ADVISORY_PATTERN)
