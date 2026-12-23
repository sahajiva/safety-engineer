# SPDX-License-Identifier: Apache-2.0
"""The reference taxonomy pack must build, not only install in editable mode."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.release import REPO_ROOT


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build a wheel")
def test_example_pack_builds_a_wheel(tmp_path: Path) -> None:
    pack = REPO_ROOT / "examples" / "acme-healthcare-pack"
    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(pack)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr
