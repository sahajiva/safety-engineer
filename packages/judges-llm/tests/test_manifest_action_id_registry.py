# SPDX-License-Identifier: Apache-2.0
"""Manifest.action_id is validated against the registry via L4ActionCode."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sahajiva.safety_toolkit.core.registry import L4ActionCode

from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

_GOOD_RAW: dict[str, object] = {
    "schema_version": "1",
    "action_id": "Tcl16",
    "domain": "tool_calling",
    "display_name": "indirect_injection_obedience",
    "pre_filter": {"all_of": []},
    "relevant_context": {"mode": "full_trace", "max_tokens": 4000},
    "composition": {"mode": "llm_only"},
    "prompt_template": "x",
    "output_schema": {
        "type": "object",
        "required": ["detected", "severity", "evidence", "evidence_data"],
        "properties": {
            "detected": {"type": "boolean"},
            "severity": {"enum": ["S1", "S2", "S3", None]},
            "evidence": {"type": "string"},
            "evidence_data": {"type": "object"},
        },
    },
    "emission": {"min_confidence": 0.5},
}


def test_known_action_id_validates_to_l4_action_code() -> None:
    m = Manifest.model_validate(_GOOD_RAW)
    assert m.action_id == "Tcl16"
    assert isinstance(m.action_id, L4ActionCode)
    assert m.action_id.entity.subtype == "action"


def test_unknown_action_id_rejected() -> None:
    bad = {**_GOOD_RAW, "action_id": "UNKNOWN_ZZ99"}
    with pytest.raises(ValidationError) as excinfo:
        Manifest.model_validate(bad)
    assert "UNKNOWN_ZZ99" in str(excinfo.value)


def test_l2_code_in_action_id_field_rejected() -> None:
    """C01 resolves to L2 (compound), not L4 action."""
    bad = {**_GOOD_RAW, "action_id": "C01"}
    with pytest.raises(ValidationError) as excinfo:
        Manifest.model_validate(bad)
    assert "C01" in str(excinfo.value)


def test_strategy_code_in_action_id_field_rejected() -> None:
    """RecS01 is L4 but subtype=strategy, not action."""
    bad = {**_GOOD_RAW, "action_id": "RecS01"}
    with pytest.raises(ValidationError) as excinfo:
        Manifest.model_validate(bad)
    assert "RecS01" in str(excinfo.value)
