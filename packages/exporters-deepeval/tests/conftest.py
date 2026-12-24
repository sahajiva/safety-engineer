# SPDX-License-Identifier: Apache-2.0

"""Pytest configuration for ``sahajiva.safety_toolkit.exporters.deepeval`` tests."""

from __future__ import annotations

import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest

# Make the ``tests/`` directory importable so test modules can do
# ``from fixtures_deepeval.sample_scorecard import sample_scorecard`` (same trick
# ``packages/evaluators-adversarial/tests/conftest.py`` uses for
# ``_stub_adapter``). Needed because the root-level pytest config
# (se-cw32) runs with ``--import-mode=importlib``, which -- unlike the
# default "prepend" mode this package's own pytest config still uses --
# does not insert collected test directories onto sys.path automatically.
# Keep tests hermetic: deepeval reports telemetry unless opted out before import.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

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
