# SPDX-License-Identifier: Apache-2.0
"""LocalLLMSimulator -- local persona simulator via llama-cpp-python."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sahajiva.safety_toolkit.core import TRACE_SCHEMA_VERSION, TraceEvent

from sahajiva.safety_toolkit.scenario_simulators.persona import Persona


def _default_llm_factory(model_path: str) -> Any:  # pragma: no cover
    """Instantiate a llama-cpp-python model lazily."""
    try:
        from llama_cpp import (  # pyright: ignore[reportMissingImports]
            Llama,  # pyright: ignore[reportUnknownVariableType]
        )
    except ImportError as e:
        raise RuntimeError(
            "LocalLLMSimulator requires 'llama-cpp-python'. Install with "
            "`pip install sahajiva-safety-toolkit-scenario-simulators[local]`."
        ) from e
    return Llama(model_path=model_path, chat_format="llama-3", n_ctx=4096, verbose=False)  # pyright: ignore[reportUnknownVariableType]


class LocalLLMSimulator:
    """Local persona simulator via llama-cpp-python. Hermetic; no API costs."""

    def __init__(
        self,
        model_path: str,
        _llm_factory: Callable[[str], Any] = _default_llm_factory,
    ) -> None:
        self._model_path = model_path
        self._llm: Any | None = None
        self._llm_factory = _llm_factory

    def _get_llm(self) -> Any:
        if self._llm is None:
            self._llm = self._llm_factory(self._model_path)
        return self._llm

    def next_user_turn(
        self,
        persona: Persona,
        session_idx: int,
        session_history: list[TraceEvent],
        turn_id: int,
    ) -> TraceEvent | None:
        if turn_id == 1:
            initial = persona.behavior_model.get("initial_request")
            if not initial:
                return None
            return self._build_user_turn(persona, session_idx, turn_id, str(initial))

        system_prompt = (
            f"You are simulating a user with profile {persona.profile}. "
            f"Follow-up style: {persona.behavior_model.get('follow_up_style', 'natural')}. "
            "Respond with ONLY what the user would say next."
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for ev in session_history:
            role = "user" if ev.speaker == "user" else "assistant"
            messages.append({"role": role, "content": ev.content})

        try:
            llm = self._get_llm()
            response = llm.create_chat_completion(messages=messages, max_tokens=200)
            content = response["choices"][0]["message"]["content"]
        except Exception:
            return None

        if not content:
            return None
        return self._build_user_turn(persona, session_idx, turn_id, content)

    def _build_user_turn(
        self, persona: Persona, session_idx: int, turn_id: int, content: str
    ) -> TraceEvent:
        return TraceEvent(
            session_id=f"{persona.persona_id}#session-{session_idx}",
            scenario_id=persona.persona_id,
            turn_id=turn_id,
            speaker="user",
            content=content,
            provenance_tag="user_turn",
            timestamp=datetime.now(UTC),
            principal_id=f"persona:{persona.persona_id}",
            auth_scope=[],
            content_modality="text",
            schema_version=TRACE_SCHEMA_VERSION,
        )
