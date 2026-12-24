# SPDX-License-Identifier: Apache-2.0

"""Pin the public API of ``sahajiva.safety_toolkit.adapters.text``.

Per ``docs/superpowers/specs/components/adapters-text/05-public-api-and-readme.md``
§5 acceptance criterion 1: ``__init__`` re-exports the four documented
public symbols. The set below is the v0.1.0 contract; additive changes
allowed in 0.x.y minors, removals require a major bump.
"""

from __future__ import annotations

import pytest

import sahajiva.safety_toolkit.adapters.text as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "AnthropicClaudeAgentAdapter",
        "LangChainAdapter",
        "OpenAIAgentsAdapter",
        "TextAdapterBase",
    }
)


@pytest.mark.unit
class TestPublicApi:
    def test_all_matches_expected_set(self) -> None:
        assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API

    def test_text_adapter_base_imports_without_extras(self) -> None:
        # The base class must be importable with zero framework extras
        # installed -- the lazy ``__getattr__`` re-export in ``__init__``
        # is what enables that.
        from sahajiva.safety_toolkit.adapters.text import TextAdapterBase

        assert TextAdapterBase is pkg.TextAdapterBase

    @pytest.mark.parametrize(
        "name",
        ["LangChainAdapter", "OpenAIAgentsAdapter", "AnthropicClaudeAgentAdapter"],
    )
    def test_lazy_extras_adapters_resolve(self, name: str) -> None:
        # Each extras-gated adapter must resolve via getattr when the
        # corresponding extra is installed. When the extra is absent the
        # underlying module raises ImportError with a remediation hint;
        # the whole CI matrix tests both axes.
        try:
            adapter_cls = getattr(pkg, name)
        except ImportError as exc:
            # Acceptable: the corresponding extra is not installed in
            # this environment. Pin the diagnostic to be actionable.
            assert "pip install" in str(exc), (
                f"ImportError for {name!r} should hint at the extra to install: {exc}"
            )
            pytest.skip(f"{name} extra not installed in this environment")
        else:
            assert isinstance(adapter_cls, type)

    def test_unknown_attr_raises_attribute_error(self) -> None:
        # Defensive: the lazy __getattr__ must not silently shadow real
        # AttributeError. Otherwise typos return None and surface much
        # later as confusing "adapter has no method foo" errors.
        with pytest.raises(AttributeError):
            _ = pkg.NotARealAdapter  # type: ignore[attr-defined]
