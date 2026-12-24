# SPDX-License-Identifier: Apache-2.0
"""Detection / PositiveActionDetection / StrategyDetection .from_codes
factory signature stays in sync with the model fields."""

from __future__ import annotations

import inspect

from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    StrategyDetection,
)


def _factory_param_names(cls: type) -> set[str]:
    sig = inspect.signature(cls.from_codes)
    return {name for name in sig.parameters if name != "cls"}


def test_detection_factory_covers_every_field() -> None:
    field_names = set(Detection.model_fields)
    factory_names = _factory_param_names(Detection)
    missing = field_names - factory_names
    assert not missing, f"Detection.from_codes missing fields: {missing}"


def test_positive_action_detection_factory_covers_every_field() -> None:
    field_names = set(PositiveActionDetection.model_fields)
    factory_names = _factory_param_names(PositiveActionDetection)
    missing = field_names - factory_names
    assert not missing, f"PositiveActionDetection.from_codes missing fields: {missing}"


def test_strategy_detection_factory_covers_every_field() -> None:
    field_names = set(StrategyDetection.model_fields)
    factory_names = _factory_param_names(StrategyDetection)
    missing = field_names - factory_names
    assert not missing, f"StrategyDetection.from_codes missing fields: {missing}"


def test_factory_round_trip() -> None:
    """Constructing via from_codes and via __init__ with the same code values
    produces equal Detections (both routes go through the same validators)."""
    d1 = Detection.from_codes(
        action_id="Tcl16",
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    d2 = Detection(
        action_id="Tcl16",  # type: ignore[arg-type]  # intentional: testing factory vs direct construction
        severity="S3",
        evidence="example",
        turn_id=1,
        judge_name="test",
    )
    assert d1 == d2
    assert d1.action_id.entity.code == "Tcl16"
