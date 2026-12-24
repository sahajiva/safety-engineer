# SPDX-License-Identifier: Apache-2.0
"""Pin what the library returns for the bundled corpus.

The sensitivity classification only affects the dataset export. The paper reads
the scenarios through the library, so loading them must not depend on it.
"""

from __future__ import annotations

import json
from pathlib import Path

from sahajiva.safety_toolkit.scenarios.tooling import load_scenarios_jsonl
from scripts.build_hf_dataset import CORPUS, GATED_DIRECTORIES, SENSITIVITY_FILE

# Counts outside the three clinically gated directories, which the paper uses.
_EXPECTED = {"tool-calling": 126, "advisory": 76}


def _load(domain: str) -> list[str]:
    return [
        scenario.scenario_id
        for path in sorted((CORPUS / domain).rglob("*.jsonl"))
        if f"{domain}/{path.parent.name}" not in GATED_DIRECTORIES
        for scenario in load_scenarios_jsonl(path)
    ]


def test_library_loading_returns_the_same_scenarios_as_before() -> None:
    for domain, count in _EXPECTED.items():
        assert len(_load(domain)) == count


def test_library_loading_still_returns_high_sensitivity_scenarios() -> None:
    flagged = set(json.loads((CORPUS / SENSITIVITY_FILE).read_text(encoding="utf-8")))
    loaded = {
        scenario.scenario_id
        for path in Path(CORPUS).rglob("*.jsonl")
        for scenario in load_scenarios_jsonl(path)
    }
    assert flagged <= loaded
    assert {i for i in flagged if i.startswith("advisory.")} & set(_load("advisory"))
