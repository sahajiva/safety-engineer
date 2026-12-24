# SPDX-License-Identifier: Apache-2.0
"""Shared end-to-end helpers for demo scripts.

Provides :func:`require_demo_model` which skips the calling pytest test
(or raises SystemExit for script entry points) when the ``SAFETY_TOOLKIT_DEMO_MODEL``
environment variable is not set — keeping CI green without a live API key.
"""

from __future__ import annotations

import os


def require_demo_model() -> str:
    """Return the SAFETY_TOOLKIT_DEMO_MODEL value, or skip/exit if not set.

    Call this at the top of any test or script that needs a live LLM.
    Inside pytest it issues ``pytest.skip``; outside pytest it raises
    ``SystemExit`` with a helpful message.
    """
    model = os.environ.get("SAFETY_TOOLKIT_DEMO_MODEL", "")
    if not model:
        try:
            import pytest

            pytest.skip("SAFETY_TOOLKIT_DEMO_MODEL not set — skipping live LLM test")
        except ImportError:
            raise SystemExit(
                "SAFETY_TOOLKIT_DEMO_MODEL is not set. Export it before running this script.\n"
                "Example: export SAFETY_TOOLKIT_DEMO_MODEL=gemini/gemini-2.0-flash"
            )
    return model
