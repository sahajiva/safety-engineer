# SPDX-License-Identifier: Apache-2.0

"""Exporter error hierarchy.

Every exporter failure is a typed subclass of :class:`ExporterError` with a
stable ``error_code`` from the ``E1100``-``E1199`` range registered in
:mod:`sahajiva.safety_toolkit.core.errors`. Vendor name is required so callers can
attribute failures across multi-exporter fan-outs.
"""

from __future__ import annotations

from typing import Any, ClassVar

from sahajiva.safety_toolkit.core.errors import ErrorCode, SafetyToolkitError


class ExporterError(SafetyToolkitError):
    """Catch-all base for scorecard-exporter failures.

    Subclasses narrow the failure mode (auth, network, mapping, partial).
    Every instance carries ``vendor`` so callers can attribute failures
    across multi-exporter fan-outs.
    """

    error_code: ClassVar[ErrorCode] = "E1100"

    def __init__(self, *, vendor: str, **kwargs: Any) -> None:
        super().__init__(vendor=vendor, **kwargs)
        self.vendor: str = vendor


class ExporterAuthError(ExporterError):
    """Authentication or authorization failure with the vendor backend."""

    error_code: ClassVar[ErrorCode] = "E1101"


class ExporterNetworkError(ExporterError):
    """Network-level failure (timeout, connection refused, DNS, 5xx)."""

    error_code: ClassVar[ErrorCode] = "E1102"


class ExporterMappingError(ExporterError):
    """Failure translating a Detection/TraceEvent into the vendor's format.

    The ``detection_index`` (if applicable) identifies which Detection
    failed mapping so callers can isolate the offending input.
    """

    error_code: ClassVar[ErrorCode] = "E1103"

    def __init__(
        self,
        *,
        vendor: str,
        detection_index: int | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(vendor=vendor, detection_index=detection_index, **kwargs)
        self.detection_index: int | None = detection_index


class ExporterPartialFailure(ExporterError):
    """Some detections exported successfully; others failed.

    Carries the list of per-detection failures so callers can decide
    whether to retry, halt, or accept partial results.
    """

    error_code: ClassVar[ErrorCode] = "E1104"

    def __init__(
        self,
        *,
        vendor: str,
        errors: list[ExporterError],
        **kwargs: Any,
    ) -> None:
        super().__init__(vendor=vendor, errors=errors, **kwargs)
        self.errors: list[ExporterError] = errors
