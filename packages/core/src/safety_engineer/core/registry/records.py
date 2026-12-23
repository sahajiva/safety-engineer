# SPDX-License-Identifier: Apache-2.0
"""Auxiliary records returned by the registry.

Covers stats, import reports, change history, and validation issues.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

__all__ = [
    "ChangeRecord",
    "ImportReport",
    "RegistryStats",
    "ValidationIssue",
]


class ValidationIssue(BaseModel):
    """A single integrity-check finding."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file_path: str | None
    line: int | None
    message: str


class RegistryStats(BaseModel):
    """Counts surfaced by ``Registry.stats()`` for UI dashboards."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int
    by_layer: dict[str, int]
    by_domain: dict[str, int]
    by_namespace: dict[str | None, int]
    deprecated: int


class ImportReport(BaseModel):
    """Returned by ``MutableRegistry.import_yaml_directory``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    loaded_count: int
    skipped_count: int
    errors: tuple[ValidationIssue, ...]


class ChangeRecord(BaseModel):
    """Audit-log entry for a single mutation (add / update / deprecate / add_alias).

    The OSS InMemoryBackend does not persist these; ``history()`` returns
    an empty list. The hosted PostgresBackend persists them in a
    ``taxonomy_changes`` table; ``history(uuid)`` queries it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    entity_id: UUID
    actor: str | None
    timestamp: datetime
    action: Literal["add", "update", "deprecate", "add_alias"]
    before: dict[str, Any] | None
    after: dict[str, Any] | None
