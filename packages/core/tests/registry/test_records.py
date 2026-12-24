# SPDX-License-Identifier: Apache-2.0
"""Tests for the auxiliary registry records.

Covers stats, import report, change record, and validation issue.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sahajiva.safety_toolkit.core.registry.records import (
    ChangeRecord,
    ImportReport,
    RegistryStats,
    ValidationIssue,
)


def test_stats_minimal() -> None:
    s = RegistryStats(
        total=15,
        by_layer={"L1": 1, "L2": 5, "L3": 3, "L4": 6},
        by_domain={"tool_calling": 4, "recommendation": 2},
        by_namespace={None: 12, "acme-healthcare": 3},
        deprecated=1,
    )
    assert s.total == 15
    assert s.by_layer["L4"] == 6
    assert s.by_namespace["acme-healthcare"] == 3


def test_import_report_collects_loaded_and_errors() -> None:
    r = ImportReport(
        loaded_count=20,
        skipped_count=2,
        errors=(
            ValidationIssue(
                file_path="bad.yaml",
                line=5,
                message="duplicate code 'Tcl16'",
            ),
        ),
    )
    assert r.loaded_count == 20
    assert r.skipped_count == 2
    assert len(r.errors) == 1


def test_change_record_serializable() -> None:
    uuid = uuid4()
    rec = ChangeRecord(
        entity_id=uuid,
        actor="system",
        timestamp=datetime(2026, 6, 3, 12, 0, tzinfo=UTC),
        action="add",
        before=None,
        after={"code": "Tcl99"},
    )
    dumped = rec.model_dump()
    assert dumped["action"] == "add"
    assert isinstance(dumped["entity_id"], UUID)


def test_validation_issue_minimal() -> None:
    v = ValidationIssue(file_path=None, line=None, message="orphan ref")
    assert v.message == "orphan ref"
    assert v.file_path is None
    assert v.line is None
