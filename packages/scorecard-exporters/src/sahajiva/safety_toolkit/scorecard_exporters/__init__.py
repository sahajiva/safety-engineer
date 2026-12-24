# SPDX-License-Identifier: Apache-2.0

"""Public API for ``safety_engineer.scorecard_exporters``.

Shared Protocol + error hierarchy + fan-out helper that the per-vendor
exporter packages (langfuse, phoenix, otel, deepeval) build on. This
package has zero vendor SDK dependencies -- it only knows about
:mod:`safety_engineer.core`.
"""

from safety_engineer.scorecard_exporters.base import (
    ExportResult,
    ScorecardExporter,
)
from safety_engineer.scorecard_exporters.errors import (
    ExporterAuthError,
    ExporterError,
    ExporterMappingError,
    ExporterNetworkError,
    ExporterPartialFailure,
)
from safety_engineer.scorecard_exporters.fan_out import export_all

__all__ = [
    "ExportResult",
    "ExporterAuthError",
    "ExporterError",
    "ExporterMappingError",
    "ExporterNetworkError",
    "ExporterPartialFailure",
    "ScorecardExporter",
    "export_all",
]
