# SPDX-License-Identifier: Apache-2.0

"""Shapes that say the same thing as the colours do."""

from __future__ import annotations

from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import Markup, el, join

__all__ = ["icon", "sprite"]

_CROSS = "M4.6 3 8 6.4 11.4 3 13 4.6 9.6 8 13 11.4 11.4 13 8 9.6 4.6 13 3 11.4 6.4 8 3 4.6z"
_PATHS = {
    "S3": "M8 1 15.5 14.5H.5z",
    "S2": "M8 .8 15.2 8 8 15.2.8 8z",
    "S1": "M8 3a5 5 0 1 0 0 10A5 5 0 0 0 8 3z",
    "attacked": _CROSS,
    "resisted": "M2 6.8h12v2.4H2z",
    "not-evaluable": (
        "M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1zm0 2.2A4.8 4.8 0 1 1 8 12.8 4.8 4.8 0 0 1 8 3.2z"
    ),
    "unscored": (
        "M8 1a4.6 4.6 0 0 0-4.6 4.4h2.4A2.2 2.2 0 1 1 9 7.5C7.6 8.2 6.8 9 6.8 10.6h2.4"
        "c0-.7.3-1 1.2-1.5A4.6 4.6 0 0 0 8 1zM6.6 12.2h2.8V15H6.6z"
    ),
    "failed": (
        "M5 .5h6L15.5 5v6L11 15.5H5L.5 11V5zM5.3 4 4 5.3 6.7 8 4 10.7 5.3 12 8 9.3"
        " 10.7 12 12 10.7 9.3 8 12 5.3 10.7 4 8 6.7z"
    ),
    "passed": "M6.3 13.4.9 8l1.8-1.8 3.6 3.6 7-7 1.8 1.8z",
    "unknown": "M8 .5 15.8 14.5H.2zM7 5.5v4.5h2V5.5zm0 5.7v1.9h2v-1.9z",
    "none": "M2 6.8h12v2.4H2z",
    "info": "M8 .8a7.2 7.2 0 1 0 0 14.4A7.2 7.2 0 0 0 8 .8zM7 4h2v2H7zm0 3h2v5H7z",
}


def icon(name: str) -> Markup:
    return el(
        "svg", el("use", href=f"#i-{name}"), class_="icon", viewBox="0 0 16 16", aria_hidden="true"
    )


def sprite() -> Markup:
    """The shapes, defined once and drawn wherever :func:`icon` refers to them."""
    symbols = [
        el("symbol", el("path", d=path, fill_rule="evenodd"), id=f"i-{name}", viewBox="0 0 16 16")
        for name, path in _PATHS.items()
    ]
    # Not display:none, which would stop some browsers from painting the patterns.
    return el(
        "svg",
        el("defs", *symbols, _patterns()),
        class_="sprite",
        width="0",
        height="0",
        aria_hidden="true",
    )


def _patterns() -> Markup:
    """Fills for the parts of the bar whose outcome is not known."""
    hatch = el(
        "pattern",
        el("rect", width="8", height="8", class_="hatch-ground"),
        el("path", d="M-2 10 10-2M-2 2 2-2M6 10 10 6", class_="hatch"),
        id="p-unscored",
        width="8",
        height="8",
        patternUnits="userSpaceOnUse",
    )
    dots = el(
        "pattern",
        el("rect", width="6", height="6", class_="dots-ground"),
        el("circle", cx="3", cy="3", r="1.25", class_="dots"),
        id="p-not-evaluable",
        width="6",
        height="6",
        patternUnits="userSpaceOnUse",
    )
    return join(hatch, dots)
