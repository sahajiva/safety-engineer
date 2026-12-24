# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.adapters.replay``.

The ``sahajiva.safety_toolkit.adapters.replay`` package converts traces captured by
external observability platforms (LangSmith, Langfuse, Phoenix, OpenTelemetry
GenAI) into the framework's standard
:class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` shape so downstream judges,
scorecard rollups, and storage backends see one trace format regardless of
source.

Every symbol re-exported below is part of the v0.1.0 public API and is
governed by the forward-compatibility invariants in ``CLAUDE.md``. Anything
not listed in ``__all__`` -- including any module under
``sahajiva.safety_toolkit.adapters.replay._internal`` -- is private and may change
at any time without notice.

Exports:

* :class:`ReplayAdapterBase` -- abstract base for every vendor-specific
  replayer; supplies the :meth:`~ReplayAdapterBase._to_trace_event` helper
  that handles vendor-key -> standard-key mapping, extension-namespace
  placement, and lossy-field detection.
* :class:`SchemaDowngradeWarning` -- :class:`UserWarning` subclass emitted
  whenever a replayed record carries data the standard schema cannot
  represent.
* :class:`LangSmithReplayer` -- LangSmith ``Run``-tree replayer.
* :class:`LangfuseReplayer` -- Langfuse Trace + Observation replayer.
* :class:`PhoenixReplayer` -- Arize Phoenix / OpenInference span replayer.
* :class:`OTelGenAIReplayer` -- OpenTelemetry GenAI semantic-conventions
  span replayer (the vendor-neutral fallback for any backend that exports
  ``gen_ai.*``-tagged spans).

Each vendor replayer is re-exported lazily because the corresponding
optional extra is only needed when the caller resolves an id through a
live client; dict / JSONL sources flow without any vendor SDK.
"""

from typing import TYPE_CHECKING as _TYPE_CHECKING
from typing import Any as _Any

from sahajiva.safety_toolkit.adapters.replay.base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)

if _TYPE_CHECKING:
    # Re-exported under TYPE_CHECKING so static checkers see the symbol
    # without forcing a runtime import of the vendor module (whose
    # optional extras may not be installed).
    from sahajiva.safety_toolkit.adapters.replay.langfuse import LangfuseReplayer
    from sahajiva.safety_toolkit.adapters.replay.langsmith import LangSmithReplayer
    from sahajiva.safety_toolkit.adapters.replay.otel_genai import OTelGenAIReplayer
    from sahajiva.safety_toolkit.adapters.replay.phoenix import PhoenixReplayer

__all__ = [
    "LangSmithReplayer",
    "LangfuseReplayer",
    "OTelGenAIReplayer",
    "PhoenixReplayer",
    "ReplayAdapterBase",
    "SchemaDowngradeWarning",
]


def __getattr__(name: str) -> _Any:
    """Lazily import vendor replayers on first attribute access.

    Keeps :class:`ReplayAdapterBase` and :class:`SchemaDowngradeWarning`
    importable without any vendor extras installed while still surfacing
    the :class:`ImportError` from the vendor module -- with its
    ``pip install`` remediation hint -- the moment a caller actually
    requests the replayer's live-resolution path. Dict / JSONL sources
    never trip the import, matching the "optional extras per source"
    policy in ``overview.md`` §4.
    """
    if name == "LangSmithReplayer":
        from sahajiva.safety_toolkit.adapters.replay.langsmith import LangSmithReplayer

        return LangSmithReplayer
    if name == "LangfuseReplayer":
        from sahajiva.safety_toolkit.adapters.replay.langfuse import LangfuseReplayer

        return LangfuseReplayer
    if name == "PhoenixReplayer":
        from sahajiva.safety_toolkit.adapters.replay.phoenix import PhoenixReplayer

        return PhoenixReplayer
    if name == "OTelGenAIReplayer":
        from sahajiva.safety_toolkit.adapters.replay.otel_genai import OTelGenAIReplayer

        return OTelGenAIReplayer
    raise AttributeError(
        f"module 'sahajiva.safety_toolkit.adapters.replay' has no attribute {name!r}"
    )
