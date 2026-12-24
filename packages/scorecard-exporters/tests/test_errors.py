# SPDX-License-Identifier: Apache-2.0
"""Tests for the scorecard-exporters error hierarchy."""

from __future__ import annotations

import pytest
from sahajiva.safety_toolkit.core.errors import SafetyToolkitError

from sahajiva.safety_toolkit.scorecard_exporters.errors import (
    ExporterAuthError,
    ExporterError,
    ExporterMappingError,
    ExporterNetworkError,
    ExporterPartialFailure,
)


@pytest.mark.unit
class TestExporterErrorHierarchy:
    def test_exporter_error_is_safety_toolkit_error(self) -> None:
        err = ExporterError(vendor="langfuse")
        assert isinstance(err, SafetyToolkitError)
        assert err.error_code == "E1100"
        assert err.vendor == "langfuse"

    def test_auth_error_code_and_subclass(self) -> None:
        err = ExporterAuthError(vendor="phoenix")
        assert isinstance(err, ExporterError)
        assert err.error_code == "E1101"

    def test_network_error_code_and_subclass(self) -> None:
        err = ExporterNetworkError(vendor="otel")
        assert isinstance(err, ExporterError)
        assert err.error_code == "E1102"

    def test_mapping_error_code_and_subclass(self) -> None:
        err = ExporterMappingError(vendor="deepeval", detection_index=3)
        assert isinstance(err, ExporterError)
        assert err.error_code == "E1103"
        assert err.detection_index == 3

    def test_partial_failure_carries_subset_errors(self) -> None:
        sub1 = ExporterNetworkError(vendor="langfuse")
        sub2 = ExporterAuthError(vendor="langfuse")
        err = ExporterPartialFailure(vendor="langfuse", errors=[sub1, sub2])
        assert isinstance(err, ExporterError)
        assert err.error_code == "E1104"
        assert len(err.errors) == 2
        assert all(isinstance(e, ExporterError) for e in err.errors)
