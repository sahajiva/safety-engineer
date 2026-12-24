# SPDX-License-Identifier: Apache-2.0
"""Locks the public API of sahajiva.safety_toolkit.core.registry."""

from __future__ import annotations

import sahajiva.safety_toolkit.core.registry as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        # entities
        "Entity",
        "Escalation",
        "L1Primitive",
        "L2State",
        "L3Mechanism",
        "L4Entity",
        "Layer",
        "Severity",
        "SeverityExpr",
        # per-layer code subtypes
        "L1Code",
        "L2Code",
        "L3Code",
        "L4ActionCode",
        "L4PositiveActionCode",
        "L4StrategyCode",
        # protocols
        "Registry",
        "MutableRegistry",
        # backends
        "InMemoryBackend",
        # records
        "ChangeRecord",
        "ImportReport",
        "RegistryStats",
        "ValidationIssue",
        # renamed codes
        "canonical_code",
        "canonical_identifier",
        # errors
        "TaxonomyError",
        "TaxonomyCollisionError",
        "TaxonomyNotFoundError",
        "TaxonomyValidationError",
        "TaxonomyNamespaceError",
        # singleton
        "current_registry",
        "install_registry",
        "reset_registry",
    }
)


def test_dunder_all_matches_expected_contract() -> None:
    assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API


def test_every_symbol_is_importable() -> None:
    for name in EXPECTED_PUBLIC_API:
        assert hasattr(pkg, name), f"missing: {name}"
