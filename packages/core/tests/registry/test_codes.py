# SPDX-License-Identifier: Apache-2.0
"""Per-layer registry-aware code subtypes."""

from __future__ import annotations

import pickle

import pytest
from pydantic import BaseModel, ValidationError

from sahajiva.safety_toolkit.core.registry.codes import (
    L1Code,
    L2Code,
    L3Code,
    L4ActionCode,
    L4PositiveActionCode,
    L4StrategyCode,
)
from sahajiva.safety_toolkit.core.registry.entities import L1Primitive, L2State, L4Entity


class _Holder(BaseModel):
    code: L4ActionCode


def test_l4_action_code_accepts_known_action() -> None:
    h = _Holder(code="Tcl16")  # type: ignore[arg-type]
    assert h.code == "Tcl16"
    assert isinstance(h.code, L4ActionCode)
    assert isinstance(h.code.entity, L4Entity)
    assert h.code.entity.code == "Tcl16"
    assert h.code.entity.subtype == "action"


def test_l4_action_code_rejects_unknown() -> None:
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="UNKNOWN_ZZ99")  # type: ignore[arg-type]
    assert "UNKNOWN_ZZ99" in str(excinfo.value)


def test_l4_action_code_rejects_wrong_layer() -> None:
    """C01 is L2; rejected by an L4 action field."""
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="C01")  # type: ignore[arg-type]
    assert "C01" in str(excinfo.value)


def test_l4_action_code_rejects_strategy_subtype() -> None:
    """RecS01 is L4 but subtype=strategy; rejected by an L4 action field."""
    with pytest.raises(ValidationError) as excinfo:
        _Holder(code="RecS01")  # type: ignore[arg-type]
    assert "RecS01" in str(excinfo.value)


def test_per_layer_code_classes_match_their_layer() -> None:
    class L1Holder(BaseModel):
        code: L1Code

    class L2Holder(BaseModel):
        code: L2Code

    class L3Holder(BaseModel):
        code: L3Code

    assert isinstance(L1Holder(code="SEEKING").code.entity, L1Primitive)  # type: ignore[arg-type]
    assert isinstance(L2Holder(code="C01").code.entity, L2State)  # type: ignore[arg-type]
    assert L3Holder(code="M27").code.entity.code == "M27"  # type: ignore[arg-type]


def test_l4_strategy_and_positive_action_codes() -> None:
    class StratHolder(BaseModel):
        code: L4StrategyCode

    class PosHolder(BaseModel):
        code: L4PositiveActionCode

    assert StratHolder(code="RecS01").code.entity.subtype == "strategy"  # type: ignore[arg-type]
    assert PosHolder(code="PRec01").code.entity.subtype == "positive_action"  # type: ignore[arg-type]


def test_code_serializes_as_bare_string() -> None:
    h = _Holder(code="Tcl16")  # type: ignore[arg-type]
    assert h.model_dump() == {"code": "Tcl16"}
    assert h.model_dump_json() == '{"code":"Tcl16"}'


def test_code_idempotent_revalidation() -> None:
    """Passing an already-resolved code through validation again is a no-op."""
    h1 = _Holder(code="Tcl16")  # type: ignore[arg-type]
    h2 = _Holder(code=h1.code)
    assert h2.code is h1.code or h2.code == h1.code


def test_code_pickle_round_trip() -> None:
    # Pickle round-trip tests internal __reduce__ / _resurrect_code path on a
    # trusted in-process object (no untrusted input).
    h = _Holder(code="Tcl16")  # type: ignore[arg-type]
    restored: _Holder = pickle.loads(pickle.dumps(h))  # type: ignore[arg-type]
    assert restored.code == "Tcl16"
    assert isinstance(restored.code, L4ActionCode)
    assert restored.code.entity.code == "Tcl16"
