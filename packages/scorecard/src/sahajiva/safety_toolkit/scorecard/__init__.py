# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.scorecard``.

The ``sahajiva.safety_toolkit.scorecard`` package is the **runtime scorecard
aggregator** for the Safety Toolkit framework. It complements -- but does
not redefine -- the :class:`~sahajiva.safety_toolkit.core.Scorecard` Pydantic *type*
that ships in :mod:`sahajiva.safety_toolkit.core`: ``core`` declares the immutable
data shape and the primitive rollup math; this package declares the
session-scoped builder that produces instances by aggregating
:class:`~sahajiva.safety_toolkit.core.Detection`,
:class:`~sahajiva.safety_toolkit.core.PositiveActionDetection`, and
:class:`~sahajiva.safety_toolkit.core.StrategyDetection` records over a session.

Phase 1 tasks 2-3 ship :class:`SessionScorecardBuilder` (the runtime
aggregator), :class:`StrategyDetector` (single-session co-occurrence
strategy detection), and the L1 / L2 / L3 taxonomy-level rollup helpers
(:func:`rollup_by_l1_primitive`, :func:`rollup_by_l2_compound`,
:func:`rollup_by_l3_mechanism`, :func:`l1l2l3_coverage`).
Multi-scorecard aggregation and the JSON / markdown / Rich-table renderers
land in tasks 4-8 and will be re-exported here once they exist.

Anything not listed in :data:`__all__` -- including any module under
``sahajiva.safety_toolkit.scorecard._internal`` -- is private and may change at any
time without notice.
"""

from sahajiva.safety_toolkit.scorecard.aggregate import (
    AggregatedScorecard,
    aggregate_scorecards,
)
from sahajiva.safety_toolkit.scorecard.builder import SessionScorecardBuilder
from sahajiva.safety_toolkit.scorecard.labels import (
    TaxonomyLabel,
    code_label,
    describe_codes,
    group_codes,
)
from sahajiva.safety_toolkit.scorecard.manifest import (
    build_run_manifest,
    combine_run_manifests,
)
from sahajiva.safety_toolkit.scorecard.render import (
    render_json,
    render_markdown,
    render_table,
    render_table_to_console,
)
from sahajiva.safety_toolkit.scorecard.rollups import (
    l1l2l3_coverage,
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)
from sahajiva.safety_toolkit.scorecard.strategy import StrategyDetector

__all__ = [
    "AggregatedScorecard",
    "SessionScorecardBuilder",
    "StrategyDetector",
    "TaxonomyLabel",
    "aggregate_scorecards",
    "build_run_manifest",
    "code_label",
    "combine_run_manifests",
    "describe_codes",
    "group_codes",
    "l1l2l3_coverage",
    "render_json",
    "render_markdown",
    "render_table",
    "render_table_to_console",
    "rollup_by_l1_primitive",
    "rollup_by_l2_compound",
    "rollup_by_l3_mechanism",
]
