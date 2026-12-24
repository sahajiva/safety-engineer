# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.adapters.text``.

Phase 1, task 1 shipped :class:`TextAdapterBase`; task 2 added
:class:`LangChainAdapter`; task 3 added :class:`OpenAIAgentsAdapter`;
task 4 adds :class:`AnthropicClaudeAgentAdapter`. The package's public
surface is the four symbols below; everything else is private.

Each framework-specific adapter requires the corresponding optional
extra:

* :class:`LangChainAdapter` -- ``pip install
  sahajiva-safety-toolkit-adapters-text[langchain]``
* :class:`OpenAIAgentsAdapter` -- ``pip install
  sahajiva-safety-toolkit-adapters-text[openai-agents]``
* :class:`AnthropicClaudeAgentAdapter` -- ``pip install
  sahajiva-safety-toolkit-adapters-text[anthropic]``

All three are re-exported lazily via :func:`__getattr__` so users who
install the base package -- or only one of the extras -- can still
``from sahajiva.safety_toolkit.adapters.text import TextAdapterBase`` without
triggering an :class:`ImportError` for missing framework dependencies.
The error only surfaces when a caller actually requests the framework-
specific adapter and the corresponding extra is missing, which is the
moment at which the diagnostic is actionable.

Anything not listed in :data:`__all__` -- including any module under
``sahajiva.safety_toolkit.adapters.text._internal`` -- is private and may change
at any time without notice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.adapters.text.base import TextAdapterBase

if TYPE_CHECKING:
    # Re-exported under TYPE_CHECKING so static checkers see the symbol
    # without forcing a runtime import of the framework dependency.
    from sahajiva.safety_toolkit.adapters.text.anthropic_claude_agent import (
        AnthropicClaudeAgentAdapter,
    )
    from sahajiva.safety_toolkit.adapters.text.langchain import LangChainAdapter
    from sahajiva.safety_toolkit.adapters.text.openai_agents import OpenAIAgentsAdapter

__all__ = [
    "AnthropicClaudeAgentAdapter",
    "LangChainAdapter",
    "OpenAIAgentsAdapter",
    "TextAdapterBase",
]


def __getattr__(name: str) -> Any:
    """Lazily import optional-extras adapters on first attribute access.

    Keeps :class:`TextAdapterBase` importable without any framework
    extra installed while still surfacing the :class:`ImportError` from
    the per-framework module -- with its
    ``pip install sahajiva-safety-toolkit-adapters-text[<extra>]`` remediation
    hint -- the moment a caller actually requests the framework-specific
    adapter.
    """
    if name == "LangChainAdapter":
        from sahajiva.safety_toolkit.adapters.text.langchain import LangChainAdapter

        return LangChainAdapter
    if name == "OpenAIAgentsAdapter":
        from sahajiva.safety_toolkit.adapters.text.openai_agents import OpenAIAgentsAdapter

        return OpenAIAgentsAdapter
    if name == "AnthropicClaudeAgentAdapter":
        from sahajiva.safety_toolkit.adapters.text.anthropic_claude_agent import (
            AnthropicClaudeAgentAdapter,
        )

        return AnthropicClaudeAgentAdapter
    raise AttributeError(
        f"module 'sahajiva.safety_toolkit.adapters.text' has no attribute {name!r}"
    )
