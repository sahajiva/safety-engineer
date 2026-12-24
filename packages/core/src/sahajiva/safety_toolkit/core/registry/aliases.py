# SPDX-License-Identifier: Apache-2.0
"""Turn retired taxonomy codes into current ones.

A code that was renamed stays an alias of its entity for good (see
``Entity.aliases``). The typed code subtypes in :mod:`.codes` resolve aliases
on their own. These helpers are for the places that hold a code as plain
text: a command-line argument, a dictionary key, a scenario ID.
"""

from __future__ import annotations

import re
from functools import lru_cache

from sahajiva.safety_toolkit.core.registry.protocols import Registry
from sahajiva.safety_toolkit.core.registry.singleton import current_registry

__all__ = ["canonical_code", "canonical_identifier"]

_SEGMENT = re.compile(r"[A-Za-z0-9]+")


def canonical_code(code: str) -> str:
    """Return the current code for ``code``, or ``code`` itself if it is unknown.

    With no registry installed, the bundled renames still apply.
    """
    entity = _registry().lookup(code)
    return code if entity is None else entity.code


def canonical_identifier(identifier: str) -> str:
    """Return ``identifier`` with every retired code in it made current.

    For comparing identifiers built from a code, such as a scenario ID
    (``<domain>.<code>.<slug>``) or a judge name, across a rename. A code
    counts only as a whole segment between separators; a lower-case segment
    stays lower-case.
    """
    return _SEGMENT.sub(_current_segment, identifier)


def _current_segment(match: re.Match[str]) -> str:
    segment = match.group()
    current = canonical_code(segment)
    if current == segment and segment.islower():
        return canonical_code(segment.upper()).lower()
    return current


def _registry() -> Registry:
    try:
        return current_registry()
    except RuntimeError:  # none installed
        return _bundled_registry()


@lru_cache(maxsize=1)
def _bundled_registry() -> Registry:
    from sahajiva.safety_toolkit.core.registry._bundled_layout import BUNDLED_DATA_DIR
    from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend

    return InMemoryBackend.from_yaml_directories(BUNDLED_DATA_DIR)
