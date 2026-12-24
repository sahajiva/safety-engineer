# SPDX-License-Identifier: Apache-2.0

"""Recognise conversation history a framework re-sends to the model.

Agent loops send the whole conversation on every model call. Recording each
call's input as new events would repeat every earlier message once per call,
usually as ``retrieved_context`` (the conservative tag for assistant and tool
messages), so the trace would claim the agent retrieved its own replies and
tool results again.

:class:`ResentHistory` counts the messages already in the trace. A message in
a new prompt is skipped only when an identical message (same role key and
text) is still unmatched in that count; anything else, including history the
framework rewrote, is recorded as before. Counting per prompt keeps a message
the user really sends twice.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable

__all__ = ["ResentHistory"]


class ResentHistory:
    """Messages already recorded in the current trace, by key."""

    def __init__(self) -> None:
        self._recorded: Counter[Hashable] = Counter()
        self._unmatched: Counter[Hashable] = Counter()

    def record(self, key: Hashable) -> None:
        """Note that a message with ``key`` is now in the trace."""
        self._recorded[key] += 1

    def start_prompt(self) -> None:
        """Begin matching a new prompt against everything recorded so far."""
        self._unmatched = Counter(self._recorded)

    def is_resent(self, key: Hashable) -> bool:
        """Whether this prompt message repeats one already in the trace (consumes the match)."""
        if self._unmatched[key] > 0:
            self._unmatched[key] -= 1
            return True
        return False

    def clear(self) -> None:
        """Forget everything; the next trace starts empty."""
        self._recorded.clear()
        self._unmatched.clear()
