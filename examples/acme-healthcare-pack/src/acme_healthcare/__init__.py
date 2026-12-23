# SPDX-License-Identifier: Apache-2.0
"""Customer taxonomy pack for acme-healthcare."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    """Entry-point callable that returns the pack's taxonomy_data directory."""
    return Path(__file__).parent / "taxonomy_data"


def manifests_path() -> Path:
    """Entry-point callable that returns the pack's manifests directory."""
    return Path(__file__).parent / "manifests"
