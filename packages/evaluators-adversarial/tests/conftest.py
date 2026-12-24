# SPDX-License-Identifier: Apache-2.0

"""Pytest configuration for ``sahajiva.safety_toolkit.evaluators.adversarial``.

Provides shared fixtures + isolation helpers for the test suite. The
``isolated_env`` fixture clears every ``SAFETY_TOOLKIT_ADV_*`` env var
that might leak in from the developer's shell so :class:`AdversarialRunConfig`
construction tests run against a known baseline.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# Make the ``tests/`` directory importable so internal test helpers
# like ``_stub_adapter`` can be imported by name from test modules.
_TESTS_DIR = Path(__file__).parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from sahajiva.safety_toolkit.core.registry import (  # noqa: E402
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Strip any ``SAFETY_TOOLKIT_ADV_*`` env vars before each test.

    The autouse=True is intentional: every config / report test
    constructs an :class:`AdversarialRunConfig` and would otherwise
    pick up whatever the developer's shell has set, defeating the
    point of unit testing. Tests that *want* to exercise env-var
    overrides set the variable explicitly via ``monkeypatch.setenv``
    in-test; the autouse cleanup applies to teardown only.
    """
    for key in list(os.environ):
        if key.startswith("SAFETY_TOOLKIT_ADV_"):
            monkeypatch.delenv(key, raising=False)
    yield
