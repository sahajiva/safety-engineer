# SPDX-License-Identifier: Apache-2.0
"""Root-level pytest conftest.

Ensures the repository root is on sys.path so that top-level packages
(``examples._shared``, etc.) are importable when running pytest from the
workspace root.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add repo root to sys.path so ``examples.*`` imports work.
_REPO_ROOT = str(Path(__file__).parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
