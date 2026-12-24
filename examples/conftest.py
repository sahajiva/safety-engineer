# SPDX-License-Identifier: Apache-2.0
"""Pytest configuration for the example demos.

Installs the bundled taxonomy registry once per session so tests that
construct Detection / Manifest / scorecard records (which validate
their taxonomy fields against current_registry()) work without each
test needing to install the registry itself.
"""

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
