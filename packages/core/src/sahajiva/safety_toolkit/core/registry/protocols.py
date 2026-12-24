# SPDX-License-Identifier: Apache-2.0
"""Registry + MutableRegistry Protocols.

These are the consumer-facing contracts. Concrete backends
(InMemoryBackend, the future PostgresBackend, the future HttpBackend)
implement them. Per the design spec section 5, the same Protocols cover
OSS in-memory queries, hosted Postgres queries, and future REST API
responses — no consumer code branches on backend type.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sahajiva.safety_toolkit.core.registry.entities import Entity, L1Primitive, L4Entity, Layer
from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)

__all__ = ["MutableRegistry", "Registry"]


@runtime_checkable
class Registry(Protocol):
    """Read-only registry. The default OSS wiring is via
    :class:`sahajiva.safety_toolkit.core.registry.in_memory.InMemoryBackend`."""

    # ---- Lookup ----------------------------------------------------------
    def get(self, uuid: UUID) -> Entity | None: ...
    def lookup(self, code: str) -> Entity | None: ...
    def lookup_or_raise(self, code: str) -> Entity: ...

    # ---- Enumeration / search --------------------------------------------
    def iter_all(self) -> Iterator[Entity]: ...
    def iter_layer(self, layer: Layer) -> Iterator[Entity]: ...
    def iter_l4_domain(self, domain: str) -> Iterator[L4Entity]: ...
    def search(self, query: str, *, layer: Layer | None = None) -> list[Entity]: ...

    # ---- Cross-layer joins (replaces mappings.py) ------------------------
    def actions_targeting_l2(self, l2_uuid: UUID) -> list[L4Entity]: ...
    def actions_via_l3(self, l3_uuid: UUID) -> list[L4Entity]: ...
    def strategies_composed_of(self, action_uuid: UUID) -> list[L4Entity]: ...
    def l1_primitives_of(self, l2_uuid: UUID) -> list[L1Primitive]: ...

    # ---- UI / dashboard support ------------------------------------------
    def stats(self) -> RegistryStats: ...
    def validate_integrity(self) -> list[ValidationIssue]: ...


@runtime_checkable
class MutableRegistry(Registry, Protocol):
    """Read-write registry. Mutations carry an optional ``actor`` for
    hosted audit logs; the OSS InMemoryBackend ignores it."""

    # ---- CRUD ------------------------------------------------------------
    def add(self, entity: Entity, *, actor: str | None = None) -> None: ...
    def update(
        self,
        uuid: UUID,
        *,
        actor: str | None = None,
        **changes: Any,
    ) -> Entity: ...
    def deprecate(
        self,
        uuid: UUID,
        *,
        reason: str,
        actor: str | None = None,
    ) -> None: ...
    def add_alias(
        self,
        uuid: UUID,
        alias: str,
        *,
        actor: str | None = None,
    ) -> None: ...

    # ---- Bulk ------------------------------------------------------------
    def import_yaml_directory(
        self,
        path: Path,
        *,
        namespace: str | None = None,
        actor: str | None = None,
    ) -> ImportReport: ...
    def export_yaml(
        self,
        path: Path,
        *,
        layers: Sequence[Layer] | None = None,
    ) -> None: ...

    # ---- Audit -----------------------------------------------------------
    def history(self, uuid: UUID) -> list[ChangeRecord]: ...
