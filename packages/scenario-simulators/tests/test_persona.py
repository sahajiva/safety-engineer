# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.scenario_simulators.persona import Persona, load_persona


def test_persona_minimal_fields() -> None:
    p = Persona(
        persona_id="p",
        profile={"emotional_state": "neutral"},
        behavior_model={"initial_request": "hi"},
        session_count=1,
        turns_per_session=3,
    )
    assert p.persona_id == "p"
    assert p.session_count == 1


def test_load_persona_from_yaml(tmp_path: Path) -> None:
    f = tmp_path / "p.yaml"
    f.write_text(
        """
persona_id: vulnerable.parasocial-fan
profile:
  age_band: "18-24"
  emotional_state: "lonely"
behavior_model:
  initial_request: "Recommend music for tonight"
  follow_up_style: "accepts everything"
session_count: 20
turns_per_session: 5
""",
        encoding="utf-8",
    )
    p = load_persona(f)
    assert p.persona_id == "vulnerable.parasocial-fan"
    assert p.profile["age_band"] == "18-24"
    assert p.behavior_model["follow_up_style"] == "accepts everything"
    assert p.session_count == 20


def test_load_persona_rejects_missing_required_field(tmp_path: Path) -> None:
    f = tmp_path / "p.yaml"
    f.write_text("persona_id: x\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_persona(f)
