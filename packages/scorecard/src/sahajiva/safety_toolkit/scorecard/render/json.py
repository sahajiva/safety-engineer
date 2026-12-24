# SPDX-License-Identifier: Apache-2.0

"""JSON serialisation for :class:`Scorecard` and :class:`AggregatedScorecard`.

Thin wrapper over Pydantic's ``model_dump_json`` exposed under the
``render`` namespace for API consistency with the markdown / table
renderers. The wrapper exists so consumers can write
``render_json(scorecard)`` alongside ``render_markdown(scorecard)`` and
``render_table(scorecard)`` without remembering which inputs go through
Pydantic vs. a custom serializer.

Round-trip property: for a :class:`Scorecard` instance ``sc``,
``Scorecard.model_validate_json(render_json(sc))`` yields an equivalent
instance. The same holds for :class:`AggregatedScorecard`. This is
guaranteed by Pydantic's contract -- the renderer adds nothing beyond
``indent`` selection.
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.scorecard.aggregate import AggregatedScorecard

__all__ = ["render_json"]


def render_json(
    scorecard: Scorecard | AggregatedScorecard,
    *,
    indent: int | None = 2,
) -> str:
    """Serialise a scorecard to JSON.

    Args:
        scorecard: A :class:`Scorecard` or :class:`AggregatedScorecard`.
        indent: ``2`` (default) for pretty-printed output suitable for
            human inspection or PR comments; ``None`` for compact output
            suitable for storage or IPC where bytes matter.

    Returns:
        The JSON-encoded string. Round-trips through the corresponding
        ``model_validate_json`` classmethod without loss.
    """
    return scorecard.model_dump_json(indent=indent)
