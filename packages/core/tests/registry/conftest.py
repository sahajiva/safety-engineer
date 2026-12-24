# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures for registry tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest

import sahajiva.safety_toolkit.core.registry.singleton as _singleton_mod


@pytest.fixture(autouse=True)
def _restore_registry_after_singleton_tests() -> Generator[None, None, None]:  # pyright: ignore[reportUnusedFunction]
    """Restore the registry after each test in this subtree.

    ``test_singleton.py`` calls ``reset_registry()`` and ``install_registry()``
    directly as part of testing the singleton contract. Without this fixture the
    global singleton is left in whatever state the last singleton test left it
    in, which breaks all downstream tests that require the bundled registry.

    The restore logic: snapshot the installed registry before each test (may be
    ``None`` if not yet installed), then reinstate it after the test finishes.
    """
    before = _singleton_mod._installed  # type: ignore[attr-defined]
    yield
    _singleton_mod._installed = before  # type: ignore[attr-defined]
