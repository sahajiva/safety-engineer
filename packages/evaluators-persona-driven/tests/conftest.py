# SPDX-License-Identifier: Apache-2.0
"""Shared pytest fixtures for sahajiva-safety-toolkit-evaluators-persona-driven tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest

from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry() -> Generator[None, None, None]:  # pyright: ignore[reportUnusedFunction]
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
