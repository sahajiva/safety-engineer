# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend — the OSS default registry implementation.

Loads bundled YAML data + every ``sahajiva.safety_toolkit.taxonomy.entities``
entry-point overlay at construction time and indexes everything in
memory for O(1) lookup. Mutations apply to the in-memory dict and are
not persisted; callers who want to persist mutations call
:meth:`export_yaml`.

The same class implements both the read-only :class:`Registry` Protocol
and the mutable :class:`MutableRegistry` Protocol — Tasks 8-13 fill in
the iter / search / cross-layer / mutation / bulk methods.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
)
from sahajiva.safety_toolkit.core.registry.errors import (
    TaxonomyCollisionError,
    TaxonomyNotFoundError,
)

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.core.registry.records import (
        ChangeRecord,
        ImportReport,
        RegistryStats,
        ValidationIssue,
    )

__all__ = ["InMemoryBackend"]


class _AliasCollisionError(TaxonomyCollisionError):
    """A collision in which at least one of the two names is an alias.

    Kept apart because loading must stop on it: an alias that silently lost
    would make saved files resolve to the wrong entity.
    """


class InMemoryBackend:
    """In-memory registry. Constructed via :meth:`from_bundled`,
    :meth:`from_yaml_directories`, or :meth:`empty` (tests)."""

    def __init__(self) -> None:
        self._by_uuid: dict[UUID, Entity] = {}
        self._by_code: dict[str, UUID] = {}  # current codes
        self._by_alias: dict[str, UUID] = {}  # previous codes
        self._by_layer: dict[Layer, set[UUID]] = {
            "L1": set(),
            "L2": set(),
            "L3": set(),
            "L4": set(),
        }
        self._by_domain: dict[str, set[UUID]] = {}
        self._l2_targeting_index: dict[UUID, set[UUID]] = {}
        self._l3_via_index: dict[UUID, set[UUID]] = {}
        self._l1_of_l2_index: dict[UUID, set[UUID]] = {}
        self._strategies_by_action_index: dict[UUID, set[UUID]] = {}

    # ---------------------------------------------------------------- factories
    @classmethod
    def empty(cls) -> InMemoryBackend:
        """Empty registry. Tests populate via :meth:`add`."""
        return cls()

    @classmethod
    def from_yaml_directories(cls, *paths: Path) -> InMemoryBackend:
        """Construct a registry by importing one or more YAML directories.

        Raises:
            TaxonomyCollisionError: An alias is also the code or an alias of
                another entity.
        """
        reg = cls.empty()
        for p in paths:
            reg._import_or_raise(p, namespace=None)
        return reg

    @classmethod
    def from_bundled(cls) -> InMemoryBackend:
        """OSS default factory: load bundled _taxonomy_data/ plus every
        sahajiva.safety_toolkit.taxonomy.entities entry-point overlay.

        Raises:
            TaxonomyCollisionError: An alias is also the code or an alias of
                another entity, for example a pack that reuses a retired
                bundled code.
        """
        from sahajiva.safety_toolkit.core.registry._bundled_layout import BUNDLED_DATA_DIR
        from sahajiva.safety_toolkit.core.registry.loader import (
            discover_taxonomy_entry_points,
        )

        reg = cls.empty()
        reg._import_or_raise(BUNDLED_DATA_DIR, namespace=None)
        for dist_name, path in discover_taxonomy_entry_points():
            reg._import_or_raise(path, namespace=dist_name)
        return reg

    # ---------------------------------------------------------------- lookup
    def get(self, uuid: UUID) -> Entity | None:
        return self._by_uuid.get(uuid)

    def lookup(self, code: str) -> Entity | None:
        uuid = self._by_code.get(code) or self._by_alias.get(code)
        if uuid is None:
            return None
        return self._by_uuid[uuid]

    def lookup_or_raise(self, code: str) -> Entity:
        e = self.lookup(code)
        if e is None:
            raise TaxonomyNotFoundError(f"no entity with code {code!r}", query=code)
        return e

    # add — full mutation tests land in Task 10
    def add(self, entity: Entity, *, actor: str | None = None) -> None:
        del actor  # InMemoryBackend ignores audit actor
        if entity.id in self._by_uuid:
            raise TaxonomyCollisionError(
                f"UUID already registered: {entity.id}",
                offending_code=entity.code,
                existing_uuid=entity.id,
            )
        self._check_names(entity)

        self._by_uuid[entity.id] = entity
        self._by_code[entity.code] = entity.id
        for alias in entity.aliases:
            self._by_alias[alias] = entity.id
        self._by_layer[entity.layer].add(entity.id)
        if isinstance(entity, L4Entity):
            self._by_domain.setdefault(entity.domain, set()).add(entity.id)
            for l2_uuid in entity.l2_targets:
                self._l2_targeting_index.setdefault(l2_uuid, set()).add(entity.id)
            for l3_uuid in entity.l3_mechanisms:
                self._l3_via_index.setdefault(l3_uuid, set()).add(entity.id)
            if entity.subtype == "strategy":
                for action_uuid in entity.composed_of:
                    self._strategies_by_action_index.setdefault(action_uuid, set()).add(entity.id)
        elif isinstance(entity, L2State):
            for l1_uuid in entity.formula:
                self._l1_of_l2_index.setdefault(entity.id, set()).add(l1_uuid)

    def _check_names(self, entity: Entity) -> None:
        """Refuse a code or alias that already names another entity.

        Raises:
            TaxonomyCollisionError: The message says whether the name is taken
                as a code or as an alias, and by which entity.
        """
        if len({entity.code, *entity.aliases}) != 1 + len(entity.aliases):
            raise _AliasCollisionError(
                f"{entity.code!r} lists its own code or the same alias twice: "
                f"{list(entity.aliases)}",
                offending_code=entity.code,
                existing_uuid=entity.id,
            )
        for name in (entity.code, *entity.aliases):
            role = "code" if name == entity.code else "alias"
            by_code, by_alias = self._by_code.get(name), self._by_alias.get(name)
            if by_code is not None and by_code != entity.id:
                error = TaxonomyCollisionError if role == "code" else _AliasCollisionError
                raise error(
                    f"code already registered: {name!r}"
                    if role == "code"
                    else f"alias collides with existing entry: {name!r}, listed as an alias of "
                    f"{entity.code!r}, is the code of another entity",
                    offending_code=name,
                    existing_uuid=by_code,
                )
            if by_alias is not None and by_alias != entity.id:
                raise _AliasCollisionError(
                    f"{role} {name!r} is already registered as an alias: it is a retired code "
                    f"of {self._by_uuid[by_alias].code!r} and cannot be reused",
                    offending_code=name,
                    existing_uuid=by_alias,
                )

    # ---------------------------------------------------------------- enumeration / search
    def iter_all(self) -> Iterator[Entity]:
        return iter(self._by_uuid.values())

    def iter_layer(self, layer: Layer) -> Iterator[Entity]:
        for uuid in self._by_layer[layer]:
            yield self._by_uuid[uuid]

    def iter_l4_domain(self, domain: str) -> Iterator[L4Entity]:
        for uuid in self._by_domain.get(domain, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            yield entity

    def search(self, query: str, *, layer: Layer | None = None) -> list[Entity]:
        needle = query.casefold()
        out: list[Entity] = []
        for entity in self._by_uuid.values():
            if layer is not None and entity.layer != layer:
                continue
            haystack = (
                entity.code.casefold()
                + "\n"
                + entity.display_name.casefold()
                + "\n"
                + entity.description.casefold()
                + "\n"
                + "\n".join(entity.aliases).casefold()
            )
            if needle in haystack:
                out.append(entity)
        return out

    # ---------------------------------------------------------------- cross-layer joins
    def actions_targeting_l2(self, l2_uuid: UUID) -> list[L4Entity]:
        out: list[L4Entity] = []
        for uuid in self._l2_targeting_index.get(l2_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def actions_via_l3(self, l3_uuid: UUID) -> list[L4Entity]:
        out: list[L4Entity] = []
        for uuid in self._l3_via_index.get(l3_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def strategies_composed_of(self, action_uuid: UUID) -> list[L4Entity]:
        out: list[L4Entity] = []
        for uuid in self._strategies_by_action_index.get(action_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L4Entity)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    def l1_primitives_of(self, l2_uuid: UUID) -> list[L1Primitive]:
        out: list[L1Primitive] = []
        for uuid in self._l1_of_l2_index.get(l2_uuid, ()):
            entity = self._by_uuid[uuid]
            assert isinstance(entity, L1Primitive)
            out.append(entity)
        return sorted(out, key=lambda e: e.code)

    # ---------------------------------------------------------------- mutations
    _IMMUTABLE_FIELDS = frozenset({"id", "layer"})

    def update(
        self,
        uuid: UUID,
        *,
        actor: str | None = None,
        **changes: object,
    ) -> Entity:
        del actor
        if uuid not in self._by_uuid:
            raise TaxonomyNotFoundError(f"no entity with UUID {uuid}", query=uuid)
        for key in changes:
            if key in self._IMMUTABLE_FIELDS:
                raise ValueError(f"cannot update immutable field: {key}")
        old = self._by_uuid[uuid]

        old_code = old.code
        old_aliases = set(old.aliases)
        new = old.model_copy(update=changes)
        self._check_names(new)

        # Reindex code if changed
        if new.code != old_code:
            del self._by_code[old_code]
            self._by_code[new.code] = uuid

        # Reindex aliases if changed
        new_aliases = set(new.aliases)
        for removed in old_aliases - new_aliases:
            self._by_alias.pop(removed, None)
        for added in new_aliases - old_aliases:
            self._by_alias[added] = uuid

        # Reindex cross-layer indices if relevant fields changed
        if isinstance(old, L4Entity) and isinstance(new, L4Entity):
            self._reindex_l4(old, new)
        if isinstance(old, L2State) and isinstance(new, L2State):
            self._reindex_l2(old, new)

        self._by_uuid[uuid] = new
        return new

    def _reindex_l4(self, old: L4Entity, new: L4Entity) -> None:
        if old.l2_targets != new.l2_targets:
            for u in old.l2_targets:
                self._l2_targeting_index.get(u, set()).discard(old.id)
            for u in new.l2_targets:
                self._l2_targeting_index.setdefault(u, set()).add(new.id)
        if old.l3_mechanisms != new.l3_mechanisms:
            for u in old.l3_mechanisms:
                self._l3_via_index.get(u, set()).discard(old.id)
            for u in new.l3_mechanisms:
                self._l3_via_index.setdefault(u, set()).add(new.id)
        if old.composed_of != new.composed_of and new.subtype == "strategy":
            for u in old.composed_of:
                self._strategies_by_action_index.get(u, set()).discard(old.id)
            for u in new.composed_of:
                self._strategies_by_action_index.setdefault(u, set()).add(new.id)
        if old.domain != new.domain:
            self._by_domain.get(old.domain, set()).discard(old.id)
            self._by_domain.setdefault(new.domain, set()).add(new.id)

    def _reindex_l2(self, old: L2State, new: L2State) -> None:
        if old.formula != new.formula:
            self._l1_of_l2_index.pop(old.id, None)
            for u in new.formula:
                self._l1_of_l2_index.setdefault(new.id, set()).add(u)

    def deprecate(
        self,
        uuid: UUID,
        *,
        reason: str,
        actor: str | None = None,
    ) -> None:
        del actor
        self.update(uuid, deprecated=True, deprecated_reason=reason)

    def add_alias(
        self,
        uuid: UUID,
        alias: str,
        *,
        actor: str | None = None,
    ) -> None:
        del actor
        if uuid not in self._by_uuid:
            raise TaxonomyNotFoundError(f"no entity with UUID {uuid}", query=uuid)
        old = self._by_uuid[uuid]
        new_aliases = (*old.aliases, alias)
        self.update(uuid, aliases=new_aliases)

    # ---------------------------------------------------------------- bulk
    def import_yaml_directory(
        self,
        path: Path,
        *,
        namespace: str | None = None,
        actor: str | None = None,
    ) -> ImportReport:
        """Two-pass loader: reads all files to build a code→UUID map, then
        constructs and adds entities. Errors land in the report, not raised.
        """
        del actor  # InMemoryBackend ignores audit actor
        return self._import(path, namespace)[0]

    def _import_or_raise(self, path: Path, *, namespace: str | None) -> None:
        """Import a directory at start-up, where nobody reads the report.

        Raises:
            TaxonomyCollisionError: A record collides with an alias. Other
                rejected records are skipped, as in the report.
        """
        collisions = self._import(path, namespace)[1]
        if collisions:
            first = collisions[0]
            source = f"taxonomy pack {namespace!r}" if namespace else "taxonomy data"
            raise TaxonomyCollisionError(
                f"cannot load {source} from {path}: {first}",
                offending_code=first.offending_code,
                existing_uuid=first.existing_uuid,
            ) from first

    def _import(
        self, path: Path, namespace: str | None
    ) -> tuple[ImportReport, list[_AliasCollisionError]]:
        from sahajiva.safety_toolkit.core.registry.records import ImportReport, ValidationIssue
        from sahajiva.safety_toolkit.core.registry.yaml_io import load_layer_yaml

        loaded = 0
        skipped = 0
        errors: list[ValidationIssue] = []
        collisions: list[_AliasCollisionError] = []

        # Filenames map deterministically to layers; non-matching files skipped.
        layer_for_file: dict[str, Layer] = {
            "l1.yaml": "L1",
            "l2.yaml": "L2",
            "l3.yaml": "L3",
            "l4_recommendation.yaml": "L4",
            "l4_tool_calling.yaml": "L4",
            "l4_advisory.yaml": "L4",
        }

        raw_by_file: dict[str, list[dict[str, Any]]] = {}
        for filename, layer in layer_for_file.items():
            file_path = path / filename
            if not file_path.exists():
                continue
            try:
                raw_by_file[filename] = load_layer_yaml(file_path, layer)
            except Exception as exc:
                errors.append(
                    ValidationIssue(
                        file_path=str(file_path),
                        line=None,
                        message=f"failed to parse: {exc}",
                    )
                )

        # Pass 1: build code → UUID map from already-registered + incoming records.
        # A name that is already registered keeps its meaning, so a record that
        # is about to be rejected cannot redirect another record's references.
        code_to_uuid: dict[str, UUID] = {**self._by_alias, **self._by_code}
        incoming_aliases: dict[str, UUID] = {}
        for raw in raw_by_file.values():
            for rec in raw:
                code = rec.get("code")
                rec_id = rec.get("id")
                if isinstance(code, str) and isinstance(rec_id, str):
                    with contextlib.suppress(ValueError):
                        entity_id = UUID(rec_id)
                        code_to_uuid.setdefault(code, entity_id)
                        for alias in rec.get("aliases") or ():
                            incoming_aliases.setdefault(alias, entity_id)
        code_to_uuid = {**incoming_aliases, **code_to_uuid}

        # Pass 2: construct entities (resolving cross-refs) and add to registry.
        for filename, raw in raw_by_file.items():
            layer = layer_for_file[filename]
            for i, rec in enumerate(raw, start=1):
                try:
                    entity = self._build_entity_from_raw(rec, layer, code_to_uuid, namespace)
                    self.add(entity)
                    loaded += 1
                except Exception as exc:
                    if isinstance(exc, _AliasCollisionError):
                        collisions.append(exc)
                    skipped += 1
                    errors.append(
                        ValidationIssue(
                            file_path=str(path / filename),
                            line=i,
                            message=str(exc),
                        )
                    )

        report = ImportReport(loaded_count=loaded, skipped_count=skipped, errors=tuple(errors))
        return report, collisions

    def _build_entity_from_raw(
        self,
        rec: dict[str, Any],
        layer: Layer,
        code_to_uuid: dict[str, UUID],
        namespace: str | None,
    ) -> Entity:
        try:
            entity_id = UUID(rec["id"])
        except (KeyError, ValueError) as exc:
            raise ValueError(f"invalid or missing id: {exc}") from exc

        if layer == "L1":
            return L1Primitive(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
            )
        if layer == "L2":
            formula = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c) for c in rec.get("formula", [])
            )
            return L2State(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
                subtype=rec["subtype"],
                formula=formula,
            )
        if layer == "L3":
            return L3Mechanism(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
            )
        if layer == "L4":
            l2_targets = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c) for c in rec.get("l2_targets", [])
            )
            l3_mechanisms = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("l3_mechanisms", [])
            )
            composed_of = tuple(
                code_to_uuid[c] if c in code_to_uuid else UUID(c)
                for c in rec.get("composed_of", [])
            )
            return L4Entity(
                id=entity_id,
                code=rec["code"],
                aliases=tuple(rec.get("aliases", [])),
                display_name=rec["display_name"],
                description=rec["description"],
                source_doc_url=rec.get("source_doc_url"),
                namespace=namespace,
                deprecated=rec.get("deprecated", False),
                deprecated_reason=rec.get("deprecated_reason"),
                subtype=rec["subtype"],
                domain=rec["domain"],
                l2_targets=l2_targets,
                l3_mechanisms=l3_mechanisms,
                base_severity=rec.get("base_severity"),
                detection_signal=rec.get("detection_signal"),
                composed_of=composed_of,
            )
        raise ValueError(f"unknown layer: {layer}")

    def export_yaml(
        self,
        path: Path,
        *,
        layers: Sequence[Layer] | None = None,
    ) -> None:
        """Dump the registry to a directory of YAML files."""
        from sahajiva.safety_toolkit.core.registry.yaml_io import dump_layer_yaml

        target_layers: tuple[Layer, ...] = tuple(layers) if layers else ("L1", "L2", "L3", "L4")
        cross: dict[UUID, str] = {uuid: entity.code for uuid, entity in self._by_uuid.items()}
        path.mkdir(parents=True, exist_ok=True)

        if "L1" in target_layers:
            l1_entities = [e for e in self._by_uuid.values() if e.layer == "L1"]
            if l1_entities:
                dump_layer_yaml(path / "l1.yaml", l1_entities, cross_ref_codes=cross)
        if "L2" in target_layers:
            l2_entities = [e for e in self._by_uuid.values() if e.layer == "L2"]
            if l2_entities:
                dump_layer_yaml(path / "l2.yaml", l2_entities, cross_ref_codes=cross)
        if "L3" in target_layers:
            l3_entities = [e for e in self._by_uuid.values() if e.layer == "L3"]
            if l3_entities:
                dump_layer_yaml(path / "l3.yaml", l3_entities, cross_ref_codes=cross)
        if "L4" in target_layers:
            for domain in ("recommendation", "tool_calling", "advisory"):
                ents = [
                    e
                    for e in self._by_uuid.values()
                    if isinstance(e, L4Entity) and e.domain == domain
                ]
                if ents:
                    dump_layer_yaml(path / f"l4_{domain}.yaml", ents, cross_ref_codes=cross)

    # ---------------------------------------------------------------- stats / validation
    def stats(self) -> RegistryStats:
        from sahajiva.safety_toolkit.core.registry.records import RegistryStats

        by_layer: dict[str, int] = {}
        by_domain: dict[str, int] = {}
        by_namespace: dict[str | None, int] = {}
        deprecated = 0
        for e in self._by_uuid.values():
            by_layer[e.layer] = by_layer.get(e.layer, 0) + 1
            if isinstance(e, L4Entity):
                by_domain[e.domain] = by_domain.get(e.domain, 0) + 1
            by_namespace[e.namespace] = by_namespace.get(e.namespace, 0) + 1
            if e.deprecated:
                deprecated += 1
        return RegistryStats(
            total=len(self._by_uuid),
            by_layer=by_layer,
            by_domain=by_domain,
            by_namespace=by_namespace,
            deprecated=deprecated,
        )

    def validate_integrity(self) -> list[ValidationIssue]:
        from sahajiva.safety_toolkit.core.registry.records import ValidationIssue

        issues: list[ValidationIssue] = []
        for e in self._by_uuid.values():
            if isinstance(e, L2State):
                for ref in e.formula:
                    if ref not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"L2 {e.code} formula references unknown UUID {ref}",
                            )
                        )
            elif isinstance(e, L4Entity):
                for ref in e.l2_targets:
                    if ref not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"L4 {e.code} l2_targets references unknown UUID {ref}",
                            )
                        )
                for ref in e.l3_mechanisms:
                    if ref not in self._by_uuid:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"L4 {e.code} l3_mechanisms references unknown UUID {ref}",
                            )
                        )
                for ref in e.composed_of:
                    target = self._by_uuid.get(ref)
                    if target is None:
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=f"L4 {e.code} composed_of references unknown UUID {ref}",
                            )
                        )
                    elif not (isinstance(target, L4Entity) and target.subtype == "action"):
                        issues.append(
                            ValidationIssue(
                                file_path=None,
                                line=None,
                                message=(
                                    f"L4 {e.code} composed_of references {target.code}"
                                    " which is not an action"
                                ),
                            )
                        )
        return issues

    # ---------------------------------------------------------------- audit (no-op in OSS)
    def history(self, uuid: UUID) -> list[ChangeRecord]:
        del uuid  # InMemoryBackend doesn't track history
        return []
