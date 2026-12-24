# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for ``sahajiva.safety_toolkit.adapters.text`` tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the ``tests/`` directory importable so this file and ``test_base.py``
# can import ``_StubTextAdapter`` from ``text_adapter_stub``. The helper is not
# imported from ``conftest`` because that name is ambiguous to type checkers.
# ``tests/`` intentionally has no ``__init__.py`` (removed in se-cw32 to
# avoid a root-wide pytest collection clash: several packages each had a
# ``tests/__init__.py``, which collide under the identical ``tests.conftest``
# dotted module name once every package is collected in one root-level
# session), so pytest no longer inserts this directory onto sys.path
# automatically.
_TESTS_DIR = Path(__file__).parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from sahajiva.safety_toolkit.core import AdapterContext  # noqa: E402
from text_adapter_stub import _StubTextAdapter  # noqa: E402


@pytest.fixture
def ctx() -> AdapterContext:
    """A representative :class:`AdapterContext` for emit tests."""
    return AdapterContext(
        session_id="sess-test-001",
        principal_id="user:42",
        auth_scope=["chat:read", "chat:write"],
        tenant_id="tenant-alpha",
    )


@pytest.fixture
def adapter(ctx: AdapterContext) -> _StubTextAdapter:
    """A constructed adapter bound to the shared test context."""
    return _StubTextAdapter(ctx)
