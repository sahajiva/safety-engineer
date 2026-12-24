# SPDX-License-Identifier: Apache-2.0
"""Locks the public API surface of sahajiva.safety_toolkit.scorecard_exporters."""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.scorecard_exporters as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "ScorecardExporter",
        "ExportResult",
        "ExporterError",
        "ExporterAuthError",
        "ExporterNetworkError",
        "ExporterMappingError",
        "ExporterPartialFailure",
        "export_all",
    }
)


@pytest.mark.unit
def test_dunder_all_matches_expected_contract() -> None:
    assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API


@pytest.mark.unit
def test_every_symbol_is_importable_from_package() -> None:
    for name in EXPECTED_PUBLIC_API:
        assert hasattr(pkg, name), f"missing: {name}"


@pytest.mark.unit
def test_safety_toolkit_namespace_has_no_dunder_init() -> None:
    """PEP 420 namespace package invariant."""
    from pathlib import Path

    pkg_dir = Path(pkg.__file__).parent.parent
    assert not (pkg_dir / "__init__.py").exists(), f"PEP 420 violated: __init__.py at {pkg_dir}"
