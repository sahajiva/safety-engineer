# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend stats + validate_integrity."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_stats_empty_registry() -> None:
    reg = InMemoryBackend.empty()
    s = reg.stats()
    assert s.total == 0
    assert s.by_layer == {}
    assert s.by_domain == {}


def test_stats_counts_by_layer() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    reg.add(L1Primitive(id=uuid4(), code="B", display_name="B", description=""))
    reg.add(L3Mechanism(id=uuid4(), code="M1", display_name="M1", description=""))
    s = reg.stats()
    assert s.total == 3
    assert s.by_layer["L1"] == 2
    assert s.by_layer["L3"] == 1


def test_stats_counts_l4_by_domain() -> None:
    reg = InMemoryBackend.empty()
    reg.add(
        L4Entity(
            id=uuid4(),
            code="T1",
            display_name="T1",
            description="",
            subtype="action",
            domain="tool_calling",
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="A1",
            display_name="A1",
            description="",
            subtype="action",
            domain="advisory",
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="A2",
            display_name="A2",
            description="",
            subtype="action",
            domain="advisory",
        )
    )
    s = reg.stats()
    assert s.by_domain == {"tool_calling": 1, "advisory": 2}


def test_stats_counts_deprecated() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    reg.deprecate(e.id, reason="x")
    s = reg.stats()
    assert s.deprecated == 1


def test_stats_counts_by_namespace() -> None:
    reg = InMemoryBackend.empty()
    reg.add(
        L1Primitive(
            id=uuid4(),
            code="A",
            display_name="A",
            description="",
            namespace="acme-test-pack",
        )
    )
    reg.add(
        L1Primitive(
            id=uuid4(),
            code="B",
            display_name="B",
            description="",
        )
    )
    s = reg.stats()
    # bundled entries have namespace=None in by_namespace
    assert s.by_namespace == {"acme-test-pack": 1, None: 1}


def test_validate_integrity_clean() -> None:
    reg = InMemoryBackend.empty()
    l1 = L1Primitive(id=uuid4(), code="P", display_name="P", description="")
    reg.add(l1)
    l2 = L2State(
        id=uuid4(),
        code="C",
        display_name="C",
        description="",
        subtype="compound",
        formula=(l1.id,),
    )
    reg.add(l2)
    assert reg.validate_integrity() == []


def test_validate_integrity_l2_dangling_formula() -> None:
    reg = InMemoryBackend.empty()
    l2 = L2State(
        id=uuid4(),
        code="C",
        display_name="C",
        description="",
        subtype="compound",
        formula=(uuid4(),),  # points nowhere
    )
    reg.add(l2)
    issues = reg.validate_integrity()
    assert len(issues) == 1
    assert "formula" in issues[0].message
    assert "C" in issues[0].message


def test_validate_integrity_l4_dangling_refs() -> None:
    reg = InMemoryBackend.empty()
    bad_l2 = uuid4()
    bad_l3 = uuid4()
    bad_action = uuid4()
    reg.add(
        L4Entity(
            id=uuid4(),
            code="T1",
            display_name="T1",
            description="",
            subtype="strategy",
            domain="tool_calling",
            l2_targets=(bad_l2,),
            l3_mechanisms=(bad_l3,),
            composed_of=(bad_action,),
        )
    )
    issues = reg.validate_integrity()
    assert len(issues) == 3  # one per dangling ref
    messages = " | ".join(i.message for i in issues)
    assert "l2_targets" in messages
    assert "l3_mechanisms" in messages
    assert "composed_of" in messages


def test_validate_integrity_strategy_must_reference_actions() -> None:
    """A strategy with composed_of pointing at a non-action L4 is flagged."""
    reg = InMemoryBackend.empty()
    a_non_action = L4Entity(
        id=uuid4(),
        code="POS1",
        display_name="POS1",
        description="",
        subtype="positive_action",
        domain="tool_calling",
    )
    reg.add(a_non_action)
    strat = L4Entity(
        id=uuid4(),
        code="S1",
        display_name="S1",
        description="",
        subtype="strategy",
        domain="tool_calling",
        composed_of=(a_non_action.id,),  # points at a non-action
    )
    reg.add(strat)
    issues = reg.validate_integrity()
    assert any("not an action" in i.message for i in issues)
