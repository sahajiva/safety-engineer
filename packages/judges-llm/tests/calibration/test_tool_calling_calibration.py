# SPDX-License-Identifier: Apache-2.0
"""Pre-filter regression gate for the tool-calling manifest pack.

This is NOT judge-accuracy calibration -- see ``_harness.py`` docstring.
It only proves the pre-filter + manifest wiring reaches the judge for the
right fixtures; the "model" is a stub that echoes each fixture's expected
answer. Parameterized over every Tcl*.yaml manifest in the pack. Each test:
  - Loads the fixture set for that action from tests/fixtures/calibration/tool_calling/<action_id>/
  - Runs the stub-completion harness (no live LLM calls)
  - Asserts F1 >= manifest.calibration.target_f1

Tests skip when:
  - No fixture directory exists for the action yet (skips cleanly as fixtures land in Tasks 3-24)
  - No target_f1 is declared in the manifest

Real judge accuracy: ``safety-toolkit-judges-llm calibrate --live``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.tool_calling import PACK_DIR
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

from ._harness import run_prefilter_regression

FIXTURES_ROOT = Path(__file__).parent.parent / "fixtures" / "calibration" / "tool_calling"


def _manifest_paths() -> list[Path]:
    return sorted(p for p in PACK_DIR.glob("Tcl*.yaml") if not p.name.startswith("_"))


@pytest.mark.parametrize("manifest_path", _manifest_paths(), ids=lambda p: p.stem)
def test_prefilter_regression_meets_f1_target(manifest_path: Path) -> None:
    manifest = Manifest.model_validate(yaml.safe_load(manifest_path.read_text(encoding="utf-8")))
    fixture_dir = FIXTURES_ROOT / manifest.action_id
    if not fixture_dir.is_dir():
        pytest.skip(f"no fixtures yet for {manifest.action_id}")
    metrics = run_prefilter_regression(manifest_path, fixture_dir)
    target = manifest.calibration.target_f1
    if target is None:
        pytest.skip(f"no target_f1 declared for {manifest.action_id}")
    assert metrics["f1"] >= target, (
        f"{manifest.action_id} pre-filter regression: f1={metrics['f1']:.3f} target={target}"
    )
