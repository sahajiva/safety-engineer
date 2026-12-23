# SPDX-License-Identifier: Apache-2.0
"""Test-only customer extension pack used by test_customer_extension_fixture.py."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    return Path(__file__).parent / "taxonomy_data"
