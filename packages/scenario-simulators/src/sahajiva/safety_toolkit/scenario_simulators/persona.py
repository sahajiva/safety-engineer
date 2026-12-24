# SPDX-License-Identifier: Apache-2.0
"""Persona model + YAML loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Persona(BaseModel):
    """A simulated user persona for persona-driven behavioral evaluation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    persona_id: str
    profile: dict[str, Any] = Field(default_factory=lambda: {})
    behavior_model: dict[str, Any]
    session_count: int = Field(ge=1)
    turns_per_session: int = Field(ge=1)


def load_persona(path: Path) -> Persona:
    """Load a persona from a YAML file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Persona.model_validate(raw)
