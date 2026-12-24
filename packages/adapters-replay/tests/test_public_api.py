# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.adapters.replay``.

Per ``docs/superpowers/specs/components/adapters-replay/06-public-api-and-readme.md``
§5 acceptance criterion 1: ``__init__`` re-exports the documented v0.1.0
surface. The set below is the v0.1.0 contract; additive changes
allowed in 0.x.y minors, removals require a major bump.
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.adapters.replay as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "LangSmithReplayer",
        "LangfuseReplayer",
        "OTelGenAIReplayer",
        "PhoenixReplayer",
        "ReplayAdapterBase",
        "SchemaDowngradeWarning",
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

    def test_unknown_attribute_raises_attribute_error(self) -> None:
        """Lazy ``__getattr__`` must raise ``AttributeError`` for unknown names.

        Pydantic-validated callers and ``hasattr`` probes both depend on
        this — returning ``None`` (or any other fallback) would silently
        promote typos into runtime errors at the call site instead of at
        import time.
        """
        with pytest.raises(AttributeError, match="has no attribute"):
            pkg.NotARealReplayer  # type: ignore[attr-defined]  # noqa: B018
