# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.scenarios.tooling``.

Per ``docs/superpowers/specs/components/scenarios-tooling/05-public-api-and-readme.md``
§5 acceptance criterion 1: ``__init__`` re-exports the documented v0.1.0
surface (the format-layer types, the validator surface, the scaffold
helper). The CLI is exposed via ``[project.scripts]`` and is not part of
the importable surface.
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.scenarios.tooling as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "Difficulty",
        "ReproducibilityMetadata",
        "Scenario",
        "ScenarioInput",
        "ScenarioLicense",
        "ScenarioMetadata",
        "ScenarioValidator",
        "ValidationIssue",
        "ValidationReport",
        "load_scenarios_jsonl",
        "scaffold_scenario",
        "validate_directory",
        "validate_file",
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
        # Defensive: any non-underscore name that isn't a submodule and
        # isn't in EXPECTED must be flagged. Submodules (like
        # ``format``, ``validator``, ``scaffold``, ``cli``) are
        # legitimately reachable as attributes of the package object.
        from types import ModuleType

        leaked = {
            name
            for name in dir(pkg)
            if not name.startswith("_")
            and not isinstance(getattr(pkg, name), ModuleType)
            and name not in EXPECTED_PUBLIC_API
        }

        assert leaked == set(), f"unexpected public symbols: {leaked}"
