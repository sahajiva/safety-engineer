# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.scorecard``.

Per ``docs/superpowers/specs/components/scorecard/08-public-api-and-readme.md``
§5 acceptance criterion 1: ``__init__`` re-exports the documented v0.1.0
surface (18 symbols spanning the runtime builder, strategy detector,
cross-session aggregation, run manifests, taxonomy-level rollups, taxonomy labels, and
three renderers).
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.scorecard as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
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
    }
)


@pytest.mark.unit
class TestPublicApi:
    def test_all_matches_expected_set(self) -> None:
        assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API

    def test_every_documented_name_is_importable(self) -> None:
        for name in EXPECTED_PUBLIC_API:
            assert hasattr(pkg, name), f"missing public symbol: {name!r}"

    def test_no_extra_public_symbols_leaked(self) -> None:
        # Submodules are legitimately reachable as attributes of the
        # package object; only complain about non-module non-underscore
        # names that are not in EXPECTED.
        from types import ModuleType

        leaked = {
            name
            for name in dir(pkg)
            if not name.startswith("_")
            and not isinstance(getattr(pkg, name), ModuleType)
            and name not in EXPECTED_PUBLIC_API
        }

        assert leaked == set(), f"unexpected public symbols: {leaked}"
