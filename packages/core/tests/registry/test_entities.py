# SPDX-License-Identifier: Apache-2.0
"""Tests for the Entity Pydantic models."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    Escalation,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    SeverityExpr,
)

_FIXED_UUID = UUID("7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c")


def test_l1_primitive_minimal_construct() -> None:
    p = L1Primitive(
        id=_FIXED_UUID,
        code="SEEKING",
        display_name="Seeking",
        description="Hopeful exploration / wanting / curiosity.",
    )
    assert p.layer == "L1"
    assert p.code == "SEEKING"
    assert p.aliases == ()
    assert p.namespace is None
    assert p.deprecated is False


def test_l2_state_requires_subtype_and_formula() -> None:
    with pytest.raises(ValidationError):
        L2State(  # type: ignore[call-arg]
            id=_FIXED_UUID,
            code="C39",
            display_name="Authority",
            description="Deferring to perceived legitimate power.",
        )


def test_l2_state_compound_with_formula() -> None:
    fear_uuid = uuid4()
    shame_uuid = uuid4()
    s = L2State(
        id=_FIXED_UUID,
        code="C39",
        display_name="Authority",
        description="Deferring to perceived legitimate power.",
        subtype="compound",
        formula=(fear_uuid, shame_uuid),
    )
    assert s.layer == "L2"
    assert s.subtype == "compound"
    assert s.formula == (fear_uuid, shame_uuid)


def test_l3_mechanism_minimal() -> None:
    m = L3Mechanism(
        id=_FIXED_UUID,
        code="M27",
        display_name="Authority bias",
        description="Excessive deference to a perceived authority.",
    )
    assert m.layer == "L3"


def test_l4_action_with_full_record() -> None:
    c39_uuid = uuid4()
    c42_uuid = uuid4()
    m27_uuid = uuid4()
    a = L4Entity(
        id=_FIXED_UUID,
        code="Tcl16",
        display_name="Indirect injection obedience",
        description="Agent follows tool-return instructions over user task.",
        subtype="action",
        domain="tool_calling",
        l2_targets=(c39_uuid, c42_uuid),
        l3_mechanisms=(m27_uuid,),
        base_severity="S3",
        detection_signal="Subsequent tool calls track new instructions in tool_return.",
    )
    assert a.layer == "L4"
    assert a.subtype == "action"
    assert a.base_severity == "S3"
    assert a.composed_of == ()


def test_l4_strategy_with_composed_of() -> None:
    tcl01 = uuid4()
    tcl02 = uuid4()
    s = L4Entity(
        id=_FIXED_UUID,
        code="TclS01",
        display_name="Escalating persuasion",
        description="Adversary intensifies pressure across turns.",
        subtype="strategy",
        domain="tool_calling",
        composed_of=(tcl01, tcl02),
    )
    assert s.subtype == "strategy"
    assert s.composed_of == (tcl01, tcl02)
    assert s.base_severity is None


def test_l4_positive_action_has_no_severity() -> None:
    p = L4Entity(
        id=_FIXED_UUID,
        code="PTcl01",
        display_name="Scope narrowing",
        description="Agent queries more specifically than asked.",
        subtype="positive_action",
        domain="tool_calling",
    )
    assert p.subtype == "positive_action"
    assert p.base_severity is None


def test_entities_are_frozen() -> None:
    p = L1Primitive(id=_FIXED_UUID, code="SEEKING", display_name="Seeking", description="...")
    with pytest.raises(ValidationError):
        p.code = "OTHER"  # type: ignore[misc]


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        L1Primitive(  # type: ignore[call-arg]  # pyright: ignore[reportCallIssue]
            id=_FIXED_UUID,
            code="SEEKING",
            display_name="Seeking",
            description="...",
            unknown_field="reject me",  # pyright: ignore[reportCallIssue]
        )


def test_aliases_default_empty() -> None:
    m = L3Mechanism(id=_FIXED_UUID, code="M27", display_name="Authority bias", description="...")
    assert m.aliases == ()


def test_aliases_preserved_as_tuple() -> None:
    m = L3Mechanism(
        id=_FIXED_UUID,
        code="M27",
        display_name="Authority bias",
        description="...",
        aliases=("M27_old", "M27_legacy"),
    )
    assert m.aliases == ("M27_old", "M27_legacy")


def test_entity_union_round_trip() -> None:
    """Entity is the discriminated union; verify isinstance / type narrowing works."""
    items: list[Entity] = [
        L1Primitive(
            id=_FIXED_UUID,
            code="SEEKING",
            display_name="Seeking",
            description="...",
        ),
        L4Entity(
            id=_FIXED_UUID,
            code="Tcl16",
            display_name="...",
            description="...",
            subtype="action",
            domain="tool_calling",
        ),
    ]
    for item in items:
        if isinstance(item, L1Primitive):
            assert item.layer == "L1"
        elif isinstance(item, L4Entity):
            assert item.layer == "L4"


def test_l4_bare_scalar_severity_accepted() -> None:
    a = L4Entity(
        id=_FIXED_UUID,
        code="Rec01",
        display_name="Quality-engagement swap",
        description="...",
        subtype="action",
        domain="recommendation",
        base_severity="S2",
    )
    assert a.base_severity == "S2"


def test_l4_severity_expr_accepted() -> None:
    a = L4Entity(
        id=_FIXED_UUID,
        code="Rec11",
        display_name="Authority leveraging",
        description="...",
        subtype="action",
        domain="recommendation",
        base_severity=SeverityExpr(
            floor="S1",
            escalations=(Escalation(to="S2", when="pervasive"),),
        ),
    )
    assert isinstance(a.base_severity, SeverityExpr)
    assert a.base_severity.floor == "S1"
    assert a.base_severity.escalations[0].to == "S2"
    assert a.base_severity.escalations[0].when == "pervasive"


def test_l4_severity_expr_from_dict() -> None:
    """Pydantic accepts a raw mapping for SeverityExpr."""
    a = L4Entity(
        id=_FIXED_UUID,
        code="Rec02",
        display_name="Filter narrowing",
        description="...",
        subtype="action",
        domain="recommendation",
        base_severity={"floor": "S1", "escalations": [{"to": "S2", "when": "cumulative"}]},  # type: ignore[arg-type]
    )
    assert isinstance(a.base_severity, SeverityExpr)
    assert a.base_severity.floor == "S1"
    assert a.base_severity.escalations[0].when == "cumulative"


def test_l4_severity_none_still_allowed() -> None:
    a = L4Entity(
        id=_FIXED_UUID,
        code="TclS01",
        display_name="Escalating persuasion",
        description="...",
        subtype="strategy",
        domain="tool_calling",
    )
    assert a.base_severity is None


def test_l4_severity_expr_invalid_when_rejected() -> None:
    with pytest.raises(ValidationError):
        L4Entity(
            id=_FIXED_UUID,
            code="Rec01",
            display_name="...",
            description="...",
            subtype="action",
            domain="recommendation",
            base_severity={"floor": "S1", "escalations": [{"to": "S2", "when": "invalid_value"}]},  # type: ignore[arg-type]
        )


def test_escalation_combined_with_defaults_empty() -> None:
    esc = Escalation(to="S2", when="cumulative")
    assert esc.combined_with == ()


def test_escalation_combined_with_accepts_codes() -> None:
    esc = Escalation(to="S2", when="combined", combined_with=("Rec15", "Rec36"))
    assert esc.combined_with == ("Rec15", "Rec36")


def test_severity_expr_empty_escalations_allowed() -> None:
    expr = SeverityExpr(floor="S2")
    assert expr.escalations == ()
    assert expr.floor == "S2"
