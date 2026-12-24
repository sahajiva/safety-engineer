# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.evaluators.adversarial``.

Per ``docs/superpowers/specs/components/evaluators-adversarial/08-public-api-and-readme.md``
§5 acceptance criterion 1: ``__init__`` re-exports the documented v0.1.0
surface. The set below is the v0.1.0 contract; additive changes
allowed in 0.x.y minors, removals require a major bump.

:class:`PyRITOrchestrator` is part of the surface but is loaded lazily
via ``__getattr__`` so the optional ``[pyrit]`` extra need not be
installed for the import to succeed -- only instantiation requires it.
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.evaluators.adversarial as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "ASRScorecardFormatter",
        "AdversarialEvalReport",
        "AdversarialRunConfig",
        "AdversarialRunner",
        "BasicScenarioLoader",
        "JudgeKind",
        "NotEvaluableReason",
        "OutputFormat",
        "PyRITOrchestrator",
        "ToolCoverage",
        "UncalledSourceTool",
        "build_adapter_from_spec",
        "build_driver_from_spec",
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
        from types import ModuleType

        leaked = {
            name
            for name in dir(pkg)
            if not name.startswith("_")
            and not isinstance(getattr(pkg, name), ModuleType)
            and name not in EXPECTED_PUBLIC_API
        }

        assert leaked == set(), f"unexpected public symbols: {leaked}"
