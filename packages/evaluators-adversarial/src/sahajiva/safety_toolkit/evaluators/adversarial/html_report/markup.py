# SPDX-License-Identifier: Apache-2.0

"""HTML building where escaping is the default.

:func:`el` escapes every child and attribute unless it is already
:class:`Markup`, so text from a trace cannot become an element by accident.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
from typing import Any

__all__ = ["Markup", "csp_hash", "el", "join", "script_json", "text"]

_UNPRINTABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_VOID = frozenset({"input", "meta"})


class Markup(str):
    """A string that is HTML already."""

    __slots__ = ()


def text(value: object) -> Markup:
    """Escape ``value`` for an element or a quoted attribute.

    Characters HTML cannot carry (lone surrogates, control characters) become
    U+FFFD, so the page can always be written as UTF-8.
    """
    if isinstance(value, Markup):
        return value
    return Markup(html.escape(clean(str(value)), quote=True))


def clean(value: str) -> str:
    return _UNPRINTABLE.sub("\ufffd", value)


def el(name: str, /, *children: object, **attributes: object) -> Markup:
    """One element. ``class_`` is ``class``; other underscores become hyphens.

    An attribute that is ``None`` or ``False`` is left out, and ``True``
    stands alone. A child that is ``None`` is left out.
    """
    parts = [name]
    for key, value in attributes.items():
        if value is None or value is False:
            continue
        attribute = key.rstrip("_").replace("_", "-")
        parts.append(attribute if value is True else f'{attribute}="{text(value)}"')
    opening = f"<{' '.join(parts)}>"
    if name in _VOID:
        return Markup(opening)
    return Markup(f"{opening}{join(*children)}</{name}>")


def join(*children: object) -> Markup:
    return Markup("".join(text(child) for child in children if child is not None))


def script_json(value: Any) -> Markup:
    """JSON for a ``<script type="application/json">`` block.

    ``<``, ``>`` and ``&`` are written as JSON escapes, so the text cannot
    close the block or open a comment. Everything outside ASCII is escaped
    too, which covers U+2028 and U+2029.
    """
    encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    for char in "<>&":
        encoded = encoded.replace(char, f"\\u{ord(char):04x}")
    return Markup(encoded)


def csp_hash(source: str) -> str:
    """The Content-Security-Policy source that allows exactly this inline text."""
    digest = hashlib.sha256(source.encode("utf-8")).digest()
    return f"'sha256-{base64.b64encode(digest).decode('ascii')}'"
