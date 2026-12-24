# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend cross-layer joins."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_actions_targeting_l2() -> None:
    reg = InMemoryBackend.empty()
    fear = uuid4()
    c39 = L2State(
        id=uuid4(),
        code="C39",
        display_name="Authority",
        description="...",
        subtype="compound",
        formula=(fear,),
    )
    reg.add(c39)
    tcl16 = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l2_targets=(c39.id,),
    )
    reg.add(tcl16)
    matches = [e.code for e in reg.actions_targeting_l2(c39.id)]
    assert matches == ["Tcl16"]


def test_actions_via_l3() -> None:
    reg = InMemoryBackend.empty()
    m27 = L3Mechanism(id=uuid4(), code="M27", display_name="Authority bias", description="...")
    reg.add(m27)
    tcl16 = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l3_mechanisms=(m27.id,),
    )
    reg.add(tcl16)
    matches = [e.code for e in reg.actions_via_l3(m27.id)]
    assert matches == ["Tcl16"]


def test_strategies_composed_of() -> None:
    reg = InMemoryBackend.empty()
    tcl01 = L4Entity(
        id=uuid4(),
        code="Tcl01",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
    )
    reg.add(tcl01)
    tcls01 = L4Entity(
        id=uuid4(),
        code="TclS01",
        display_name="Escalating persuasion",
        description="...",
        subtype="strategy",
        domain="tool_calling",
        composed_of=(tcl01.id,),
    )
    reg.add(tcls01)
    # strategies_composed_of(action_uuid) returns strategies that include the action
    matches = [e.code for e in reg.strategies_composed_of(tcl01.id)]
    assert matches == ["TclS01"]


def test_l1_primitives_of_l2_state() -> None:
    reg = InMemoryBackend.empty()
    fear = L1Primitive(id=uuid4(), code="FEAR", display_name="Fear", description="...")
    reg.add(fear)
    c39 = L2State(
        id=uuid4(),
        code="C39",
        display_name="Authority",
        description="...",
        subtype="compound",
        formula=(fear.id,),
    )
    reg.add(c39)
    matches = [e.code for e in reg.l1_primitives_of(c39.id)]
    assert matches == ["FEAR"]


def test_join_returns_empty_for_unknown_uuid() -> None:
    reg = InMemoryBackend.empty()
    assert reg.actions_targeting_l2(uuid4()) == []
    assert reg.actions_via_l3(uuid4()) == []
    assert reg.strategies_composed_of(uuid4()) == []
    assert reg.l1_primitives_of(uuid4()) == []
