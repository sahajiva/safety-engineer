# SPDX-License-Identifier: Apache-2.0
"""No shipped wheel may carry the retired placeholder domain.

safety-engineer.io was never registered; the project's domain is sahajiva.org.
The taxonomy YAML ships ``source_doc_url`` values, so a stale host would reach
users inside the wheel.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from scripts.release import REPO_ROOT

PLACEHOLDER = b"safety-engineer.io"
SHIPPED_PROJECTS = sorted(
    [
        *(REPO_ROOT / "packages").glob("*/pyproject.toml"),
        REPO_ROOT / "apps/docs-mcp/pyproject.toml",
    ]
)


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build wheels")
@pytest.mark.parametrize("pyproject", SHIPPED_PROJECTS, ids=lambda p: p.parent.name)
def test_wheel_does_not_contain_placeholder_domain(
    pyproject: Path, tmp_path: Path
) -> None:
    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(pyproject.parent)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr
    (wheel,) = tmp_path.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        offenders = [
            n for n in archive.namelist() if PLACEHOLDER in archive.read(n).lower()
        ]
    assert offenders == [], f"{PLACEHOLDER.decode()} found in {wheel.name}: {offenders}"
