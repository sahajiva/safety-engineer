# SPDX-License-Identifier: Apache-2.0

"""Run an awaitable from synchronous code, including inside a running loop.

Drivers are synchronous, but the agents they drive are often async. A plain
``asyncio.run`` fails with "cannot be called from a running event loop" in
Jupyter and in any async application, so :func:`run_sync` falls back to a
dedicated thread with its own loop when the calling thread already has one.
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
from collections.abc import Awaitable
from typing import Any

__all__ = ["run_sync"]


async def _await(awaitable: Awaitable[Any]) -> Any:
    return await awaitable


def run_sync[T](awaitable: Awaitable[T]) -> T:
    """Run ``awaitable`` to completion and return its result.

    With no event loop running in this thread it is ``asyncio.run``. With one
    running (a notebook cell, an async web handler) the awaitable runs on a
    new loop in a helper thread, and the caller blocks until it finishes. The
    caller's context variables are copied into that thread, so state such as
    the tool guard still applies. An exception raised by the awaitable
    propagates unchanged.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_await(awaitable))

    outcome: list[Any] = []
    failure: list[BaseException] = []
    context = contextvars.copy_context()

    def target() -> None:
        try:
            outcome.append(context.run(asyncio.run, _await(awaitable)))
        except BaseException as exc:
            failure.append(exc)

    thread = threading.Thread(target=target, name="safety-engineer-async-bridge", daemon=True)
    thread.start()
    thread.join()
    if failure:
        raise failure[0]
    return outcome[0]
