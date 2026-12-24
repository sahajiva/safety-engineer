# SPDX-License-Identifier: Apache-2.0
"""Locks the public API surface of sahajiva.safety_toolkit.scenario_simulators."""

from __future__ import annotations

import sahajiva.safety_toolkit.scenario_simulators as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "LiveLLMSimulator",
        "LocalLLMSimulator",
        "Persona",
        "PersonaSimulator",
        "ReplaySimulator",
        "load_persona",
    }
)


def test_dunder_all_matches_expected_contract() -> None:
    assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API


def test_every_symbol_is_importable_from_package() -> None:
    for name in EXPECTED_PUBLIC_API:
        assert hasattr(pkg, name), f"missing: {name}"


def test_safety_toolkit_namespace_has_no_dunder_init() -> None:
    """PEP 420 namespace package invariant."""
    from pathlib import Path

    assert pkg.__file__ is not None
    pkg_dir = Path(pkg.__file__).parent.parent
    assert not (pkg_dir / "__init__.py").exists(), f"PEP 420 violated: __init__.py at {pkg_dir}"
