# SPDX-License-Identifier: Apache-2.0
"""Public API for the taxonomy registry.

See ``docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md``
for the design rationale. The OSS default wiring is::

    from sahajiva.safety_toolkit.core.registry import (
        InMemoryBackend, current_registry, install_registry,
    )

    install_registry(InMemoryBackend.from_bundled())

Consumers depend on the ``Registry`` Protocol via ``current_registry()``.
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry.aliases import canonical_code, canonical_identifier
from sahajiva.safety_toolkit.core.registry.codes import (
    L1Code,
    L2Code,
    L3Code,
    L4ActionCode,
    L4PositiveActionCode,
    L4StrategyCode,
)
from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    Escalation,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
    Severity,
    SeverityExpr,
)
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyError,
    TaxonomyNamespaceError,
    TaxonomyNotFoundError,
    TaxonomyValidationError,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
from sahajiva.safety_toolkit.core.registry.protocols import MutableRegistry, Registry
from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)
from sahajiva.safety_toolkit.core.registry.singleton import (
    current_registry,
    install_registry,
    reset_registry,
)

__all__ = [
    "ChangeRecord",
    "Entity",
    "Escalation",
    "ImportReport",
    "InMemoryBackend",
    "L1Code",
    "L1Primitive",
    "L2Code",
    "L2State",
    "L3Code",
    "L3Mechanism",
    "L4ActionCode",
    "L4Entity",
    "L4PositiveActionCode",
    "L4StrategyCode",
    "Layer",
    "MutableRegistry",
    "Registry",
    "RegistryStats",
    "Severity",
    "SeverityExpr",
    "TaxonomyCollisionError",
    "TaxonomyError",
    "TaxonomyNamespaceError",
    "TaxonomyNotFoundError",
    "TaxonomyValidationError",
    "ValidationIssue",
    "canonical_code",
    "canonical_identifier",
    "current_registry",
    "install_registry",
    "reset_registry",
]
