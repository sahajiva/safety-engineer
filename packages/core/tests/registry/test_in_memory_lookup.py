# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend lookup methods (get / lookup / lookup_or_raise)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def _seeking() -> L1Primitive:
    return L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
    )


def test_empty_registry_returns_none() -> None:
    reg = InMemoryBackend.empty()
    assert reg.get(uuid4()) is None
    assert reg.lookup("UNKNOWN") is None


def test_lookup_or_raise_on_empty() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError):
        reg.lookup_or_raise("UNKNOWN")


def test_get_after_add() -> None:
    reg = InMemoryBackend.empty()
    e = _seeking()
    reg.add(e)
    fetched = reg.get(e.id)
    assert fetched is not None
    assert fetched.code == "SEEKING"


def test_lookup_by_current_code() -> None:
    reg = InMemoryBackend.empty()
    e = _seeking()
    reg.add(e)
    assert reg.lookup("SEEKING") is e


def test_lookup_falls_back_to_alias() -> None:
    reg = InMemoryBackend.empty()
    e = L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
        aliases=("WANTING",),
    )
    reg.add(e)
    assert reg.lookup("WANTING") is e


def test_lookup_or_raise_carries_query() -> None:
    reg = InMemoryBackend.empty()
    with pytest.raises(TaxonomyNotFoundError) as excinfo:
        reg.lookup_or_raise("XX99")
    assert excinfo.value.query == "XX99"
