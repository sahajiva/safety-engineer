# SPDX-License-Identifier: Apache-2.0
"""YAML serialization helpers for taxonomy entity files.

Bundled and customer YAML files use the same format. Cross-layer
references are stored as **codes** in YAML (readable, taxonomy-doc
compatible) and resolved to UUIDs by the InMemoryBackend at index-build
time. The functions here are layer-agnostic — they validate the
``layer`` field on each record matches the expected layer and return raw
dicts; cross-reference resolution happens upstream.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    Layer,
    SeverityExpr,
)
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyValidationError

__all__ = ["dump_layer_yaml", "load_layer_yaml"]


def load_layer_yaml(path: Path, expected_layer: Layer) -> list[dict[str, Any]]:
    """Load a layer YAML file and return raw records.

    Each record is validated to have ``layer == expected_layer`` if a
    ``layer`` field is present (it's optional in the YAML — Pydantic
    populates the layer-specific subclass default). Cross-references
    remain as codes; the registry resolves them when building indices.
    """
    if not path.is_file():
        raise TaxonomyValidationError(
            f"taxonomy YAML file not found: {path}",
            file_path=str(path),
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise TaxonomyValidationError(
            f"taxonomy YAML must be a list at the root: {path}",
            file_path=str(path),
        )

    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise TaxonomyValidationError(
                f"taxonomy YAML record must be a mapping (index {i})",
                file_path=str(path),
                line=i,
            )
        layer_value = item.get("layer")
        if layer_value is not None and layer_value != expected_layer:
            raise TaxonomyValidationError(
                f"layer mismatch at record {i}: expected {expected_layer!r}, got {layer_value!r}",
                file_path=str(path),
                line=i,
            )
        out.append(item)
    return out


def dump_layer_yaml(
    path: Path,
    entities: Iterable[Entity],
    *,
    cross_ref_codes: dict[UUID, str] | None = None,
) -> None:
    """Serialize a list of entities to YAML.

    Cross-references on L2 (``formula``) and L4 (``l2_targets``,
    ``l3_mechanisms``, ``composed_of``) are written as codes, not UUIDs.
    The caller passes a ``{uuid: code}`` lookup map containing every
    referenced UUID. Missing entries in the map raise
    :class:`TaxonomyValidationError`. Pass an empty map when the
    entities have no cross-references (e.g., L1, L3, or empty-only L4).
    """
    cross = cross_ref_codes or {}

    out: list[dict[str, Any]] = []
    for e in entities:
        rec: dict[str, Any] = {
            "id": str(e.id),
            "code": e.code,
            "display_name": e.display_name,
            "description": e.description,
        }
        if e.aliases:
            rec["aliases"] = list(e.aliases)
        if e.source_doc_url is not None:
            rec["source_doc_url"] = e.source_doc_url
        if e.namespace is not None:
            rec["namespace"] = e.namespace
        if e.deprecated:
            rec["deprecated"] = True
            if e.deprecated_reason:
                rec["deprecated_reason"] = e.deprecated_reason

        if isinstance(e, L1Primitive):
            pass
        elif isinstance(e, L2State):
            rec["subtype"] = e.subtype
            rec["formula"] = [_resolve_code(uuid, cross) for uuid in e.formula]
        elif isinstance(e, L3Mechanism):
            pass
        else:
            rec["subtype"] = e.subtype
            rec["domain"] = e.domain
            if e.l2_targets:
                rec["l2_targets"] = [_resolve_code(u, cross) for u in e.l2_targets]
            if e.l3_mechanisms:
                rec["l3_mechanisms"] = [_resolve_code(u, cross) for u in e.l3_mechanisms]
            if e.base_severity is not None:
                if isinstance(e.base_severity, SeverityExpr):
                    rec["base_severity"] = e.base_severity.model_dump()
                else:
                    rec["base_severity"] = e.base_severity
            if e.detection_signal is not None:
                rec["detection_signal"] = e.detection_signal
            if e.composed_of:
                rec["composed_of"] = [_resolve_code(u, cross) for u in e.composed_of]
        out.append(rec)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(out, sort_keys=False), encoding="utf-8")


def _resolve_code(uuid: UUID, cross: dict[UUID, str]) -> str:
    code = cross.get(uuid)
    if code is None:
        raise TaxonomyValidationError(
            f"cross-reference UUID {uuid} has no code in the lookup map",
        )
    return code
