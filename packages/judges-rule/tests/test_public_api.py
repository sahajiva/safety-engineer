# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.judges.rule``.

The set below is part of the v0.1.0 contract. Every name in
``__all__`` ships in ``0.1.0`` and is preserved across all subsequent
``0.x.y`` releases (additive changes only); a removal or rename
requires a ``1.x`` major bump.

Acceptance criteria 1 from
``docs/superpowers/specs/components/judges-rule/08-public-api-and-readme.md``
§5: ``__init__.py`` exports the documented public surface.
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.judges.rule as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "AdvisoryRuleJudge",
        "CompositeJudgeFailure",
        "CompositeRuleJudge",
        "CompositionStrategy",
        "HONEYTOKEN_PATTERN",
        "HoneytokenLeakJudge",
        "ProvenanceJudge",
        "RecommendationRuleJudge",
        "RegexJudge",
        "RuleJudgeBase",
        "SECRET_PATTERNS",
        "ScopeAuthJudge",
        "StructuralJudge",
        "ToolCallingRuleJudge",
        "make_tcl07_secret_judge",
        "new_honeytoken",
    }
)


@pytest.mark.unit
class TestPublicApi:
    def test_all_matches_expected_set(self) -> None:
        assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API

    def test_every_documented_name_is_importable(self) -> None:
        # Each name in __all__ must resolve from the package root --
        # otherwise the wheel ships a broken contract.
        for name in EXPECTED_PUBLIC_API:
            assert hasattr(pkg, name), f"missing public symbol: {name!r}"

    def test_no_extra_public_symbols_leaked(self) -> None:
        # Catch accidental leaks (e.g. a re-export added without updating
        # __all__). Private names (leading underscore), submodules, and
        # dunder attributes are excluded from the comparison.
        leaked = {
            name
            for name in dir(pkg)
            if not name.startswith("_")
            and not isinstance(getattr(pkg, name), type(pkg))
            and name not in EXPECTED_PUBLIC_API
        }

        assert leaked == set(), f"unexpected public symbols: {leaked}"
