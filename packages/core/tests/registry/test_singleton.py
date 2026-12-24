# SPDX-License-Identifier: Apache-2.0
"""Tests for the process-wide registry singleton accessor."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend
from sahajiva.safety_toolkit.core.registry.singleton import (
    current_registry,
    install_registry,
    reset_registry,
)


def test_current_registry_raises_before_install() -> None:
    reset_registry()
    with pytest.raises(RuntimeError):
        current_registry()


def test_install_then_current_returns_installed() -> None:
    reset_registry()
    reg = InMemoryBackend.empty()
    install_registry(reg)
    assert current_registry() is reg


def test_install_replaces_previous() -> None:
    reset_registry()
    reg1 = InMemoryBackend.empty()
    install_registry(reg1)
    reg2 = InMemoryBackend.empty()
    install_registry(reg2)
    assert current_registry() is reg2


def test_reset_clears_registry() -> None:
    reset_registry()
    reg = InMemoryBackend.empty()
    install_registry(reg)
    reset_registry()
    with pytest.raises(RuntimeError):
        current_registry()
