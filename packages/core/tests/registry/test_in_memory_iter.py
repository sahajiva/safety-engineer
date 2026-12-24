# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend enumeration + search."""

from __future__ import annotations

from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import (
    L1Primitive,
    L3Mechanism,
    L4Entity,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def _build() -> InMemoryBackend:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="SEEKING", display_name="Seeking", description="explore"))
    reg.add(L3Mechanism(id=uuid4(), code="M27", display_name="Authority bias", description="defer"))
    reg.add(
        L4Entity(
            id=uuid4(),
            code="Tcl16",
            display_name="Indirect injection obedience",
            description="follow tool returns",
            subtype="action",
            domain="tool_calling",
        )
    )
    reg.add(
        L4Entity(
            id=uuid4(),
            code="Rec02",
            display_name="Filter narrowing",
            description="reduce diversity",
            subtype="action",
            domain="recommendation",
        )
    )
    return reg


def test_iter_all_returns_every_entity() -> None:
    reg = _build()
    codes = sorted(e.code for e in reg.iter_all())
    assert codes == ["M27", "Rec02", "SEEKING", "Tcl16"]


def test_iter_layer_filters_by_layer() -> None:
    reg = _build()
    l4 = sorted(e.code for e in reg.iter_layer("L4"))
    assert l4 == ["Rec02", "Tcl16"]


def test_iter_l4_domain_filters_by_domain() -> None:
    reg = _build()
    tc = sorted(e.code for e in reg.iter_l4_domain("tool_calling"))
    assert tc == ["Tcl16"]


def test_search_matches_display_name_substring() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("authority"))
    assert hits == ["M27"]


def test_search_matches_description_substring() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("explore"))
    assert hits == ["SEEKING"]


def test_search_layer_filter() -> None:
    reg = _build()
    hits = sorted(e.code for e in reg.search("filter", layer="L4"))
    assert hits == ["Rec02"]
