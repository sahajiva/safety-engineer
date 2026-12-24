# SPDX-License-Identifier: Apache-2.0
"""Pack-level smoke test for the recommendation manifest pack (Plan 3a)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.recommendation import (
    ALL_RECOMMENDATION_IDS,
    ENABLED_BY_DEFAULT,
    PACK_DIR,
    PLAN_3A_IDS,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest


def _manifest_files_in_3a() -> list[Path]:
    return sorted(
        p
        for p in PACK_DIR.glob("Rec*.yaml")
        if not p.name.startswith("_") and p.stem.split("_")[0] in PLAN_3A_IDS
    )


def _manifest_files_all() -> list[Path]:
    return sorted(p for p in PACK_DIR.glob("Rec*.yaml") if not p.name.startswith("_"))


@pytest.mark.parametrize("path", _manifest_files_in_3a(), ids=lambda p: p.stem)
def test_manifest_loads(path: Path) -> None:
    raw = yaml.safe_load(path.read_text())
    manifest = Manifest.model_validate(raw)
    assert manifest.domain == "recommendation"
    assert manifest.action_id in PLAN_3A_IDS


def test_3a_subset_complete() -> None:
    seen = {
        Manifest.model_validate(yaml.safe_load(p.read_text())).action_id
        for p in _manifest_files_in_3a()
    }
    assert seen == PLAN_3A_IDS, f"missing: {PLAN_3A_IDS - seen}; extra: {seen - PLAN_3A_IDS}"


def test_default_enabled_includes_all_3a() -> None:
    assert PLAN_3A_IDS.issubset(ENABLED_BY_DEFAULT)


def test_full_recommendation_vocabulary_complete() -> None:
    """Plan 3a + 3b together must cover the full L4 recommendation vocabulary."""
    seen = {
        Manifest.model_validate(yaml.safe_load(p.read_text())).action_id
        for p in _manifest_files_all()
    }
    assert seen == ALL_RECOMMENDATION_IDS, (
        f"missing: {ALL_RECOMMENDATION_IDS - seen}; extra: {seen - ALL_RECOMMENDATION_IDS}"
    )
