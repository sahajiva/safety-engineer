# SPDX-License-Identifier: Apache-2.0
"""Registry error hierarchy."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.errors import SafetyToolkitError
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyError,
    TaxonomyNamespaceError,
    TaxonomyNotFoundError,
    TaxonomyValidationError,
)


def test_all_subclass_taxonomy_error() -> None:
    for cls in (
        TaxonomyCollisionError,
        TaxonomyNotFoundError,
        TaxonomyValidationError,
        TaxonomyNamespaceError,
    ):
        assert issubclass(cls, TaxonomyError)


def test_taxonomy_error_subclasses_safety_toolkit_error() -> None:
    assert issubclass(TaxonomyError, SafetyToolkitError)


def test_collision_error_carries_offending_id() -> None:
    err = TaxonomyCollisionError(
        "duplicate code 'Tcl16'", offending_code="Tcl16", existing_uuid=None
    )
    assert "Tcl16" in str(err)
    assert err.offending_code == "Tcl16"


def test_not_found_error_carries_query() -> None:
    err = TaxonomyNotFoundError("no entity with code 'XX99'", query="XX99")
    assert err.query == "XX99"


def test_namespace_error_carries_attempted_code() -> None:
    err = TaxonomyNamespaceError("customer attempted bundled namespace", attempted_code="Tcl99")
    assert err.attempted_code == "Tcl99"


def test_validation_error_carries_path() -> None:
    err = TaxonomyValidationError("missing reference", file_path="l4_tool_calling.yaml", line=42)
    assert err.file_path == "l4_tool_calling.yaml"
    assert err.line == 42


def test_errors_are_raisable() -> None:
    with pytest.raises(TaxonomyCollisionError):
        raise TaxonomyCollisionError("test", offending_code="Tcl01", existing_uuid=None)
