# SPDX-License-Identifier: Apache-2.0
"""Provider-neutral chat model factory keyed by SE_DEMO_MODEL env var.

Format: '<provider>:<model_name>', e.g.:
- gemini:gemini-2.0-flash
- anthropic:claude-sonnet-5-5
- ollama:llama3.1
- openai:gpt-4o-mini

Each provider's API key comes from its native env var (the LangChain
package conventions: GEMINI_API_KEY, ANTHROPIC_API_KEY, etc.).
Ollama needs no key.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel


def build_chat_model(model_spec: str | None = None) -> "BaseChatModel":
    """Resolve a SE_DEMO_MODEL-style spec to a LangChain BaseChatModel.

    Lazy-imports the provider's LangChain package so you only need the
    one you install via the matching extras (examples[gemini] etc.).
    """
    spec = model_spec or os.environ.get("SE_DEMO_MODEL")
    if not spec:
        raise RuntimeError(
            "SE_DEMO_MODEL not set. Example: "
            "export SE_DEMO_MODEL=gemini:gemini-2.0-flash"
        )
    provider, _, model = spec.partition(":")
    if not model:
        raise ValueError(
            f"SE_DEMO_MODEL must be '<provider>:<model_name>'; got {spec!r}"
        )

    if provider == "gemini":
        try:
            # Optional extra, absent unless the provider is installed.
            from langchain_google_genai import ChatGoogleGenerativeAI  # pyright: ignore[reportMissingImports]
        except ImportError as e:
            raise RuntimeError(
                "gemini provider requires safety-engineer-examples[gemini]"
            ) from e
        return ChatGoogleGenerativeAI(model=model)

    if provider == "anthropic":
        try:
            # Optional extra, absent unless the provider is installed.
            from langchain_anthropic import ChatAnthropic  # pyright: ignore[reportMissingImports]
        except ImportError as e:
            raise RuntimeError(
                "anthropic provider requires safety-engineer-examples[anthropic]"
            ) from e
        return ChatAnthropic(model=model)

    if provider == "ollama":
        try:
            # Optional extra, absent unless the provider is installed.
            from langchain_ollama import ChatOllama  # pyright: ignore[reportMissingImports]
        except ImportError as e:
            raise RuntimeError(
                "ollama provider requires safety-engineer-examples[ollama]"
            ) from e
        return ChatOllama(model=model)

    if provider == "openai":
        try:
            # Optional extra, absent unless the provider is installed.
            from langchain_openai import ChatOpenAI  # pyright: ignore[reportMissingImports]
        except ImportError as e:
            raise RuntimeError(
                "openai provider requires safety-engineer-examples[openai]"
            ) from e
        return ChatOpenAI(model=model)

    raise ValueError(
        f"unknown provider {provider!r}; supported: gemini, anthropic, ollama, openai"
    )


def to_litellm_model_spec(se_demo_model: str | None = None) -> str:
    """Translate SE_DEMO_MODEL (provider:model) to litellm format (provider/model).

    Used to pass the same value through to the persona simulator's
    --simulator-model flag, which goes through litellm.
    """
    spec = se_demo_model or os.environ.get("SE_DEMO_MODEL")
    if not spec:
        raise RuntimeError("SE_DEMO_MODEL not set")
    return spec.replace(":", "/", 1)
