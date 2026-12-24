# SPDX-License-Identifier: Apache-2.0

"""Tests for running a coroutine from synchronous driver code."""

from __future__ import annotations

import asyncio
import contextvars
import threading

import pytest

from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync

_marker: contextvars.ContextVar[str] = contextvars.ContextVar("marker", default="unset")


async def _answer() -> int:
    await asyncio.sleep(0)
    return 42


@pytest.mark.unit
class TestRunSync:
    def test_runs_without_a_running_loop(self) -> None:
        assert run_sync(_answer()) == 42

    def test_runs_inside_a_running_loop(self) -> None:
        """The Jupyter case: a loop is already running in this thread."""

        async def caller() -> int:
            return run_sync(_answer())

        assert asyncio.run(caller()) == 42

    def test_running_loop_is_not_blocked_by_another_thread_loop(self) -> None:
        async def where() -> int:
            return threading.get_ident()

        async def caller() -> bool:
            return run_sync(where()) != threading.get_ident()

        assert asyncio.run(caller()) is True

    def test_context_variables_reach_the_coroutine(self) -> None:
        async def read() -> str:
            return _marker.get()

        async def caller() -> str:
            _marker.set("from-caller")
            return run_sync(read())

        assert asyncio.run(caller()) == "from-caller"

    def test_exception_propagates_from_the_loop_thread(self) -> None:
        async def boom() -> None:
            raise ValueError("agent broke")

        async def caller() -> None:
            run_sync(boom())

        with pytest.raises(ValueError, match="agent broke"):
            asyncio.run(caller())

    def test_accepts_any_awaitable(self) -> None:
        fut_factory = asyncio.sleep(0, result="done")
        assert run_sync(fut_factory) == "done"
