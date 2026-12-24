# SPDX-License-Identifier: Apache-2.0

"""Minimal concrete :class:`TextAdapterBase` shared by the text-adapter tests."""

from __future__ import annotations

from collections.abc import Iterable

from sahajiva.safety_toolkit.adapters.text import TextAdapterBase
from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent

__all__ = ["_StubTextAdapter"]


class _StubTextAdapter(TextAdapterBase):
    """Minimal concrete subclass used to exercise the emit_* helpers.

    ``receive`` is stubbed to a no-op generator -- tests in this package
    cover the base's emit / wrap-error surfaces; framework-specific
    ``receive`` behaviour belongs to the per-framework handler tasks
    (2-4).
    """

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        return iter(())
