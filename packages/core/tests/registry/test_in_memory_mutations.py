# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend mutation methods."""

from __future__ import annotations

from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyNotFoundError,
)
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_add_collision_on_uuid() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    duplicate = L1Primitive(id=e.id, code="B", display_name="B", description="")
    with pytest.raises(TaxonomyCollisionError):
        reg.add(duplicate)


def test_add_collision_on_code() -> None:
    reg = InMemoryBackend.empty()
    reg.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))
    with pytest.raises(TaxonomyCollisionError):
        reg.add(L1Primitive(id=uuid4(), code="A", display_name="A2", description=""))


def test_update_changes_display_name() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    new_e = reg.update(e.id, display_name="Renamed A")
    assert new_e.display_name == "Renamed A"
    assert reg.get(e.id) is not None
    fetched = reg.get(e.id)
    assert fetched is not None
    assert fetched.display_name == "Renamed A"


def test_update_unknown_raises() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.update(uuid4(), display_name="X")


def test_update_cannot_change_id() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    with pytest.raises(ValueError):
        reg.update(e.id, id=uuid4())


def test_update_cannot_change_layer() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    with pytest.raises(ValueError):
        reg.update(e.id, layer="L2")


def test_deprecate_marks_entity() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    reg.deprecate(e.id, reason="replaced by B")
    fetched = reg.get(e.id)
    assert fetched is not None
    assert fetched.deprecated is True
    assert fetched.deprecated_reason == "replaced by B"


def test_deprecate_unknown_raises() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.deprecate(uuid4(), reason="x")


def test_add_alias_appends() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e)
    reg.add_alias(e.id, "A_legacy")
    fetched = reg.get(e.id)
    assert fetched is not None
    assert "A_legacy" in fetched.aliases
    # alias is now resolvable via lookup
    assert reg.lookup("A_legacy") is fetched


def test_add_alias_collision() -> None:
    reg = InMemoryBackend.empty()
    e1 = L1Primitive(id=uuid4(), code="A", display_name="A", description="")
    reg.add(e1)
    e2 = L1Primitive(id=uuid4(), code="B", display_name="B", description="")
    reg.add(e2)
    with pytest.raises(TaxonomyCollisionError):
        reg.add_alias(e2.id, "A")  # collides with e1's current code
