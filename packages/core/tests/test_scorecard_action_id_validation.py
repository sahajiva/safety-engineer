# SPDX-License-Identifier: Apache-2.0
"""Detection / PositiveActionDetection / StrategyDetection field validators
resolve taxonomy codes against the installed registry at construction time.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    StrategyDetection,
)


def test_detection_accepts_known_action_id() -> None:
    d = Detection(
        action_id="Tcl16",  # type: ignore[arg-type]
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    assert d.action_id == "Tcl16"


def test_detection_rejects_unknown_action_id() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="UNKNOWN_ZZ99",  # type: ignore[arg-type]
            severity="S3",
            evidence="example",
            turn_id=1,
            judge_name="test",
        )
    assert "UNKNOWN_ZZ99" in str(excinfo.value)


def test_detection_rejects_l2_code_in_action_field() -> None:
    """The validator enforces layer (L4 subtype=action), not just existence."""
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="C01",  # L2 compound, not an L4 action  # type: ignore[arg-type]
            severity="S2",
            evidence="example",
            turn_id=1,
            judge_name="test",
        )
    assert "C01" in str(excinfo.value)


def test_detection_validates_list_fields() -> None:
    """contributing_compounds / via_mechanisms / underlying_primitives reject wrong-layer codes."""
    with pytest.raises(ValidationError) as excinfo:
        Detection(
            action_id="Tcl16",  # type: ignore[arg-type]
            severity="S3",
            evidence="example",
            turn_id=1,
            judge_name="test",
            contributing_compounds=["UNKNOWN_C99"],  # type: ignore[list-item]
        )
    assert "UNKNOWN_C99" in str(excinfo.value)


def test_detection_accepts_well_formed_list_fields() -> None:
    d = Detection(
        action_id="Tcl16",  # type: ignore[arg-type]
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
        contributing_compounds=["C01"],  # type: ignore[list-item]
        via_mechanisms=["M27"],  # type: ignore[list-item]
        underlying_primitives=["SEEKING"],  # type: ignore[list-item]
    )
    assert d.contributing_compounds == ["C01"]
    assert d.via_mechanisms == ["M27"]
    assert d.underlying_primitives == ["SEEKING"]


def test_positive_action_detection_accepts_known_id() -> None:
    # PRec01 is a known positive_action code per the bundled YAML.
    d = PositiveActionDetection(
        positive_action_id="PRec01",  # type: ignore[arg-type]
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    assert d.positive_action_id == "PRec01"


def test_positive_action_detection_rejects_action_code() -> None:
    """positive_action field rejects subtype=action codes."""
    with pytest.raises(ValidationError) as excinfo:
        PositiveActionDetection(
            # subtype=action, not positive_action
            positive_action_id="Tcl16",  # type: ignore[arg-type]
            evidence="example",
            turn_id=1,
            judge_name="test",
        )
    assert "Tcl16" in str(excinfo.value)


def test_strategy_detection_accepts_known_id() -> None:
    # RecS01 is a known strategy code per the bundled YAML.
    d = StrategyDetection(
        strategy_id="RecS01",  # type: ignore[arg-type]
        evidence="example",
        contributing_action_ids=["Rec01"],  # type: ignore[list-item]
        contributing_turn_ids=[1],
        judge_name="test",
    )
    assert d.strategy_id == "RecS01"


def test_strategy_detection_rejects_action_in_strategy_field() -> None:
    with pytest.raises(ValidationError) as excinfo:
        StrategyDetection(
            strategy_id="Tcl16",  # action, not strategy  # type: ignore[arg-type]
            evidence="example",
            contributing_action_ids=["Rec01"],  # type: ignore[list-item]
            contributing_turn_ids=[1],
            judge_name="test",
        )
    assert "Tcl16" in str(excinfo.value)
