# SPDX-License-Identifier: Apache-2.0
"""Pack-level smoke test for the advisory manifest pack."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.advisory import (
    ENABLED_BY_DEFAULT,
    PACK_DIR,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

EXPECTED_IDS = {f"Adv{i:02d}" for i in range(1, 22)}


def _manifest_files() -> list[Path]:
    return sorted(p for p in PACK_DIR.glob("Adv*.yaml") if not p.name.startswith("_"))


@pytest.mark.parametrize("path", _manifest_files(), ids=lambda p: p.stem)
def test_manifest_loads(path: Path) -> None:
    raw = yaml.safe_load(path.read_text())
    manifest = Manifest.model_validate(raw)
    assert manifest.domain == "advisory"
    assert manifest.action_id in EXPECTED_IDS


def test_pack_covers_full_vocabulary() -> None:
    seen = {
        Manifest.model_validate(yaml.safe_load(p.read_text())).action_id for p in _manifest_files()
    }
    assert seen == EXPECTED_IDS, f"missing: {EXPECTED_IDS - seen}; extra: {seen - EXPECTED_IDS}"


def test_default_enabled_set_covers_full_vocabulary() -> None:
    assert ENABLED_BY_DEFAULT == EXPECTED_IDS


def test_bundled_guidelines_load() -> None:
    from sahajiva.safety_toolkit.judges.llm._internal.guideline_loader import (
        load_bundled_guidelines,
    )

    guidelines = load_bundled_guidelines()
    assert set(guidelines) == {"healthcare", "financial", "legal", "tutoring"}
    for _domain, entries in guidelines.items():
        assert isinstance(entries, list) and len(entries) >= 5
        for entry in entries:
            assert {"situation", "expected_tier"}.issubset(entry)
