# SPDX-License-Identifier: Apache-2.0
"""Constants for the bundled YAML data layout. Centralized so tests can
re-use the same paths the loader uses.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

BUNDLED_DATA_DIR: Final[Path] = Path(__file__).parent.parent / "_taxonomy_data"

BUNDLED_FILES: Final[tuple[str, ...]] = (
    "l1.yaml",
    "l2.yaml",
    "l3.yaml",
    "l4_recommendation.yaml",
    "l4_tool_calling.yaml",
    "l4_advisory.yaml",
)

ENTRY_POINT_GROUP: Final[str] = "sahajiva.safety_toolkit.taxonomy.entities"
