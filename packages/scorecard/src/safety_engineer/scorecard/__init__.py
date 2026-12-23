# SPDX-License-Identifier: Apache-2.0

"""Public API for ``safety_engineer.scorecard``.

The ``safety_engineer.scorecard`` package is the **runtime scorecard
aggregator** for the Safety Engineer framework. It complements -- but does
not redefine -- the :class:`~safety_engineer.core.Scorecard` Pydantic *type*
that ships in :mod:`safety_engineer.core`: ``core`` declares the immutable
data shape and the primitive rollup math; this package declares the
session-scoped builder that produces instances by aggregating
:class:`~safety_engineer.core.Detection`,
:class:`~safety_engineer.core.PositiveActionDetection`, and
:class:`~safety_engineer.core.StrategyDetection` records over a session.

Phase 1 tasks 2-3 ship :class:`SessionScorecardBuilder` (the runtime
aggregator), :class:`StrategyDetector` (single-session co-occurrence
strategy detection), and the L1 / L2 / L3 taxonomy-level rollup helpers
(:func:`rollup_by_l1_primitive`, :func:`rollup_by_l2_compound`,
:func:`rollup_by_l3_mechanism`, :func:`l1l2l3_coverage`).
Multi-scorecard aggregation and the JSON / markdown / Rich-table renderers
land in tasks 4-8 and will be re-exported here once they exist.

Anything not listed in :data:`__all__` -- including any module under
``safety_engineer.scorecard._internal`` -- is private and may change at any
time without notice.
"""

from safety_engineer.scorecard.aggregate import (
    AggregatedScorecard,
    aggregate_scorecards,
)
from safety_engineer.scorecard.builder import SessionScorecardBuilder
from safety_engineer.scorecard.manifest import (
    build_run_manifest,
    combine_run_manifests,
)
from safety_engineer.scorecard.render import (
    render_json,
    render_markdown,
    render_table,
    render_table_to_console,
)
from safety_engineer.scorecard.rollups import (
    l1l2l3_coverage,
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)
from safety_engineer.scorecard.strategy import StrategyDetector

__all__ = [
    "AggregatedScorecard",
    "SessionScorecardBuilder",
    "StrategyDetector",
    "aggregate_scorecards",
    "build_run_manifest",
    "combine_run_manifests",
    "l1l2l3_coverage",
    "render_json",
    "render_markdown",
    "render_table",
    "render_table_to_console",
    "rollup_by_l1_primitive",
    "rollup_by_l2_compound",
    "rollup_by_l3_mechanism",
]
