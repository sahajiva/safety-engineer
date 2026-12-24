# SPDX-License-Identifier: Apache-2.0
"""Manifest discovery: bundled defaults + entry-point overlays.

The registry walks one or more root directories. Each root has the layout:
    <root>/<domain>/<ACTION_ID>.yaml
Action IDs MUST be unique across roots; collisions raise rather than silently
override (silent override is the worst failure mode for this kind of
registry).

Entry-point overlay: any installed package can register a directory by
declaring [project.entry-points."sahajiva.safety_toolkit.judges_llm.actions"] in its
pyproject.toml; the value resolves to a Path that ``ManifestRegistry`` adds
as a root.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

import yaml
from sahajiva.safety_toolkit.core.registry import canonical_code

from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

__all__ = [
    "ManifestCollisionError",
    "ManifestRegistry",
    "load_manifest_yaml",
]

_ENTRY_POINT_GROUP = "sahajiva.safety_toolkit.judges_llm.actions"


class ManifestCollisionError(RuntimeError):
    """Two manifest sources both declare the same action_id."""


def load_manifest_yaml(path: Path) -> Manifest:
    """Parse a single YAML file into a validated Manifest."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Manifest.model_validate(raw)


@dataclass(frozen=True)
class _Entry:
    manifest: Manifest
    source_path: Path


@dataclass
class ManifestRegistry:
    """Action-id -> Manifest map built from one or more directory roots."""

    _entries: dict[str, _Entry] = field(default_factory=dict)

    @classmethod
    def from_directory(cls, root: Path) -> ManifestRegistry:
        return cls.from_directories([root])

    @classmethod
    def from_directories(cls, roots: Iterable[Path]) -> ManifestRegistry:
        registry = cls()
        for root in roots:
            registry._ingest_root(root)
        return registry

    @classmethod
    def from_bundled_plus_entry_points(cls, bundled_root: Path) -> ManifestRegistry:
        """Default discovery: bundled + every entry-point overlay."""
        roots: list[Path] = [bundled_root]
        for ep in entry_points(group=_ENTRY_POINT_GROUP):
            try:
                target = ep.load()
            except Exception:
                # An entry point that fails to load is a packaging bug in the
                # extension; do not crash the registry over it.
                continue
            if isinstance(target, Path):
                roots.append(target)
            elif callable(target):
                resolved = target()
                if isinstance(resolved, Path):
                    roots.append(resolved)
        return cls.from_directories(roots)

    def _ingest_root(self, root: Path) -> None:
        if not root.exists():
            return
        for yaml_path in sorted(root.rglob("*.yaml")):
            # Skip fixture YAML inside fixtures/ subdirs (those are test data
            # for the action, not manifests themselves), and any file or
            # directory segment starting with "_" (shared Jinja snippets
            # like `_shared.yaml`, guideline includes under `_guidelines/`
            # -- not full manifests, by the same convention Python uses for
            # non-public names).
            relative_parts = yaml_path.relative_to(root).parts
            if "fixtures" in relative_parts or any(p.startswith("_") for p in relative_parts):
                continue
            try:
                manifest = load_manifest_yaml(yaml_path)
            except Exception as exc:
                raise RuntimeError(f"failed to load manifest at {yaml_path}: {exc}") from exc
            if manifest.action_id in self._entries:
                prior = self._entries[manifest.action_id].source_path
                raise ManifestCollisionError(
                    f"action_id {manifest.action_id!r} declared in both "
                    f"{prior} and {yaml_path}; manifest IDs must be unique"
                )
            self._entries[manifest.action_id] = _Entry(manifest=manifest, source_path=yaml_path)

    def action_ids(self) -> list[str]:
        return sorted(self._entries.keys())

    def get(self, action_id: str) -> Manifest:
        return self._entries[canonical_code(action_id)].manifest

    def source_path(self, action_id: str) -> Path:
        return self._entries[canonical_code(action_id)].source_path

    def __iter__(self):
        for aid in self.action_ids():
            yield self._entries[aid].manifest

    def __len__(self) -> int:
        return len(self._entries)
