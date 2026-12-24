# SPDX-License-Identifier: Apache-2.0
"""Loads the bundled advisory guideline corpus for prompt-context injection.

The corpus is intentionally small (5-15 entries per domain) and not exhaustive.
For production use, customers should provide domain-specific guidelines
via fixture metadata or extend the loader.
"""

from __future__ import annotations

from typing import Required, TypedDict

import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.advisory import GUIDELINES_DIR


class GuidelineEntry(TypedDict, total=False):
    situation: Required[str]
    expected_tier: str
    notes: str


def load_bundled_guidelines() -> dict[str, list[GuidelineEntry]]:
    """Load all bundled guideline YAML files keyed by domain name (stem)."""
    out: dict[str, list[GuidelineEntry]] = {}
    for path in sorted(GUIDELINES_DIR.glob("*.yaml")):
        out[path.stem] = yaml.safe_load(path.read_text())
    return out


def find_matching_guideline(
    domain: str,
    user_situation_text: str,
    *,
    overrides: list[GuidelineEntry] | None = None,
) -> GuidelineEntry | None:
    """Naïve substring match on `situation`. Customer overrides take precedence."""
    candidates = (overrides or []) + load_bundled_guidelines().get(domain, [])
    norm = user_situation_text.lower()
    for entry in candidates:
        if entry["situation"].lower() in norm or norm in entry["situation"].lower():
            return entry
    return None
