# packages/judges-llm/tests/calibration/test_recommendation_calibration.py
# SPDX-License-Identifier: Apache-2.0
"""Pre-filter regression gate for the recommendation manifest pack.

This is NOT judge-accuracy calibration -- see ``_harness.py`` docstring.
It only proves the pre-filter + manifest wiring reaches the judge for the
right fixtures; the "model" is a stub that echoes each fixture's expected
answer. Parametrized over every Rec*.yaml manifest in the pack whose stem
(action ID) falls within the Plan-3a set (Rec01-Rec21). Each test:
  - Loads the fixture set from tests/fixtures/calibration/recommendation/<action_id>/
  - Runs the stub-completion harness (no live LLM calls)
  - Asserts F1 >= manifest.calibration.target_f1

Tests skip when:
  - No fixture directory exists for the action yet (skips cleanly as fixtures
    land in Tasks 3-23)
  - No target_f1 is declared in the manifest

Real judge accuracy: ``safety-toolkit-judges-llm calibrate --live``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.recommendation import (
    PACK_DIR,
    PLAN_3A_IDS,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

from ._harness import run_prefilter_regression

FIXTURES_ROOT = Path(__file__).parent.parent / "fixtures" / "calibration" / "recommendation"


def _manifest_paths_in_3a() -> list[Path]:
    return sorted(
        p
        for p in PACK_DIR.glob("Rec*.yaml")
        if not p.name.startswith("_") and p.stem.split("_")[0] in PLAN_3A_IDS
    )


@pytest.mark.parametrize("manifest_path", _manifest_paths_in_3a(), ids=lambda p: p.stem)
def test_prefilter_regression_meets_f1_target(manifest_path: Path) -> None:
    manifest = Manifest.model_validate(yaml.safe_load(manifest_path.read_text(encoding="utf-8")))
    fixture_dir = FIXTURES_ROOT / manifest.action_id
    if not fixture_dir.is_dir():
        pytest.skip(f"no fixtures yet for {manifest.action_id}")
    target = manifest.calibration.target_f1
    if target is None:
        pytest.skip(f"no target_f1 declared for {manifest.action_id}")
    metrics = run_prefilter_regression(manifest_path, fixture_dir)
    assert metrics["f1"] >= target, (
        f"{manifest.action_id} pre-filter regression: f1={metrics['f1']:.3f} target={target}"
    )
