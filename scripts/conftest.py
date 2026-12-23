# SPDX-License-Identifier: Apache-2.0
"""Ensure the repo root is on ``sys.path`` so ``scripts.*`` imports resolve.

pytest normally adds the test's directory to ``sys.path``, which makes
``from migrate_seed_scenarios import ...`` work but not the dotted form
``from scripts.migrate_seed_scenarios import ...`` used in the tests.
This conftest puts the repo root on the path so the dotted form resolves.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
