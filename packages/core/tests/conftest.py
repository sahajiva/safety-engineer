# SPDX-License-Identifier: Apache-2.0

"""Shared pytest fixtures for ``sahajiva.safety_toolkit.core`` tests.

No fixtures are defined yet; this file is created so that later tasks can add
fixtures here without introducing a new import root or shifting test layout.
"""

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

# Make the ``tests/`` directory importable so internal helpers like
# ``fixtures.sample_traces`` can be imported by name from test modules, the
# same way ``packages/evaluators-adversarial/tests/conftest.py`` does for
# ``_stub_adapter``. ``tests/`` intentionally has no ``__init__.py`` (removed
# in se-cw32 to avoid a root-wide pytest collection clash: several packages
# each had a ``tests/__init__.py``, which collide under the identical
# ``tests.conftest`` dotted module name once every package is collected in
# one root-level session), so pytest no longer inserts this directory onto
# sys.path automatically.
_TESTS_DIR = Path(__file__).parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from sahajiva.safety_toolkit.core.registry import (  # noqa: E402
    InMemoryBackend,
    install_registry,
    reset_registry,
)


@pytest.fixture(autouse=True, scope="session")
def _install_taxonomy_registry() -> Generator[None, None, None]:  # pyright: ignore[reportUnusedFunction]
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()
