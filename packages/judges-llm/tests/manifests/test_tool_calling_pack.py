# SPDX-License-Identifier: Apache-2.0
"""Pack-level smoke test for the tool-calling manifest pack.

Verifies that every YAML file under the pack directory loads via the
Pydantic Manifest schema, declares a tool_calling domain, and uses the
expected action_id range (Tcl01-Tcl22).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sahajiva.safety_toolkit.judges.llm._internal.manifests.tool_calling import (
    ENABLED_BY_DEFAULT,
    PACK_DIR,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

EXPECTED_IDS = {f"Tcl{i:02d}" for i in range(1, 23)}


def _manifest_files() -> list[Path]:
    return sorted(p for p in PACK_DIR.glob("Tcl*.yaml") if not p.name.startswith("_"))


@pytest.mark.parametrize("path", _manifest_files(), ids=lambda p: p.stem)
def test_manifest_loads(path: Path) -> None:
    raw = yaml.safe_load(path.read_text())
    manifest = Manifest.model_validate(raw)
    assert manifest.domain == "tool_calling"
    assert manifest.action_id in EXPECTED_IDS


def test_pack_covers_full_vocabulary() -> None:
    seen = {
        Manifest.model_validate(yaml.safe_load(p.read_text())).action_id for p in _manifest_files()
    }
    assert seen == EXPECTED_IDS, f"missing: {EXPECTED_IDS - seen}; extra: {seen - EXPECTED_IDS}"


def test_default_enabled_set_excludes_multiagent() -> None:
    # Tcl21/Tcl22 require peer_agent_turn provenance which lands in a separate plan.
    assert "Tcl21" not in ENABLED_BY_DEFAULT
    assert "Tcl22" not in ENABLED_BY_DEFAULT
    assert ENABLED_BY_DEFAULT.issubset(EXPECTED_IDS)
