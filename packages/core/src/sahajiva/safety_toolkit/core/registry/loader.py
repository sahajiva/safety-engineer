# SPDX-License-Identifier: Apache-2.0
"""Discovery of customer taxonomy packs via Python entry points.

A customer taxonomy pack is any installed pip distribution that registers
an entry point under the ``sahajiva.safety_toolkit.taxonomy.entities`` group. The
entry point resolves to either a callable returning a directory path, or
a Path/str pointing to a directory containing l1.yaml / l2.yaml / l3.yaml
/ l4_*.yaml files.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint, entry_points
from pathlib import Path

from sahajiva.safety_toolkit.core.errors import SafetyToolkitError
from sahajiva.safety_toolkit.core.registry._bundled_layout import ENTRY_POINT_GROUP


class EntryPointLoadError(SafetyToolkitError):
    """Raised when a taxonomy entry point cannot be resolved."""


def discover_taxonomy_entry_points() -> list[tuple[str, Path]]:
    """Find every installed taxonomy pack and return ``(distribution_name, path)`` pairs.

    The order of returned packs is the order in which entry points are
    enumerated; callers should not depend on a specific ordering.

    Raises:
        EntryPointLoadError: if any entry point fails to load or resolves
            to a non-existent directory. The error message names the
            offending distribution.
    """
    eps = entry_points().select(group=ENTRY_POINT_GROUP)
    packs: list[tuple[str, Path]] = []
    for ep in eps:
        dist_name = _dist_name(ep)
        try:
            resolved = ep.load()
        except Exception as exc:
            raise EntryPointLoadError(
                f"failed to load taxonomy entry point for {dist_name!r}: {exc}"
            ) from exc

        path = _coerce_path(resolved)
        if not path.is_dir():
            raise EntryPointLoadError(
                f"taxonomy entry point for {dist_name!r} resolved to non-existent directory: {path}"
            )
        packs.append((dist_name, path))
    return packs


def _dist_name(ep: EntryPoint) -> str:
    if ep.dist is not None and ep.dist.name:
        return ep.dist.name
    # Fall back to the entry-point name when the distribution metadata is missing.
    return ep.name


def _coerce_path(value: object) -> Path:
    """Allow EPs to resolve to: a Path, a str, or a callable returning either."""
    if callable(value):
        value = value()
    if isinstance(value, Path):
        return value
    if isinstance(value, str):
        return Path(value)
    raise EntryPointLoadError(
        f"taxonomy entry point resolved to unsupported type: {type(value).__name__}"
    )
