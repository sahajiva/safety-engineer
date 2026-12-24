# SPDX-License-Identifier: Apache-2.0

"""ScorecardExporter Protocol + ExportResult data carrier.

Every concrete exporter (Langfuse, Phoenix, OTel, deepeval) implements the
:class:`ScorecardExporter` Protocol. The Protocol is structural --
callers depend on this contract, not on any concrete class.

:class:`ExportResult` is the return value: a Pydantic data carrier
reporting success/failure, vendor identity, count exported, structured
errors, and free-form vendor-specific details.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field
from sahajiva.safety_toolkit.core import Scorecard, TraceEvent


class ExportResult(BaseModel):
    """The Pydantic data carrier every exporter returns.

    ``success`` is the headline. ``errors`` is the structured failure list
    when partial or full failure occurred; each entry is a dict so callers
    can format/serialize freely without a typed dependency. ``details``
    carries vendor-specific extras (e.g., Langfuse trace_id, Phoenix
    run_id) for callers who want to deep-link back to the vendor UI.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    success: bool
    vendor: str = Field(min_length=1)
    exported_count: int = Field(ge=0)
    errors: list[dict[str, Any]] = Field(default_factory=lambda: [])
    details: dict[str, Any] = Field(default_factory=lambda: {})


@runtime_checkable
class ScorecardExporter(Protocol):
    """Structural Protocol every concrete exporter implements.

    Implementations take a :class:`Scorecard` (and optionally the
    :class:`TraceEvent` sequence the detections reference) and write
    them to a vendor backend, returning an :class:`ExportResult`.

    The exporter MUST NOT raise on per-detection failures; instead it
    records them in ``ExportResult.errors`` and marks ``success=False``
    if any failures occurred. Whole-batch failures (auth, network
    unreachable) MAY raise :class:`ExporterError` subclasses.
    """

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult: ...
