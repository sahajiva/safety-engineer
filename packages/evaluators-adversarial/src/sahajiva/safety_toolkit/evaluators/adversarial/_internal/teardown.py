# SPDX-License-Identifier: Apache-2.0

"""Closing a driver without losing what the run already produced."""

from __future__ import annotations

import logging

from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import SupportsClose

_log = logging.getLogger(__name__)


def close_driver(driver: object, failure: BaseException | None = None) -> Exception | None:
    """Close ``driver`` if it supports it, and return what ``close()`` raised.

    The error is returned rather than raised so that it cannot replace
    ``failure`` (which gets a note) or discard finished results.
    """
    if not isinstance(driver, SupportsClose):
        return None
    try:
        driver.close()
    except Exception as exc:
        # Type only: the message may quote trace content.
        _log.error("Driver close() failed: %s", type(exc).__name__)
        if failure is not None:
            failure.add_note(f"Closing the driver also failed: {type(exc).__name__}")
        return exc
    return None
