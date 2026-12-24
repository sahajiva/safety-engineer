# SPDX-License-Identifier: Apache-2.0
"""Tests for the YAML serialization helpers."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from sahajiva.safety_toolkit.core.registry.entities import (
    Escalation,
    L1Primitive,
    L4Entity,
    SeverityExpr,
)
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyValidationError
from sahajiva.safety_toolkit.core.registry.yaml_io import (
    dump_layer_yaml,
    load_layer_yaml,
)


def test_round_trip_l1(tmp_path: Path) -> None:
    e = L1Primitive(
        id=uuid4(),
        code="SEEKING",
        display_name="Seeking",
        description="...",
        source_doc_url="https://example.com",
    )
    p = tmp_path / "l1.yaml"
    dump_layer_yaml(p, [e])

    # Loading raw entities (without code-resolution) — the loader's job in
    # the InMemoryBackend tests in Task 7 is to resolve cross-references.
    # Here we verify the YAML shape only.
    raw = load_layer_yaml(p, "L1")
    assert len(raw) == 1
    assert raw[0]["code"] == "SEEKING"
    assert UUID(raw[0]["id"]) == e.id


def test_round_trip_l4_with_code_references(tmp_path: Path) -> None:
    """Cross-layer references are stored as codes in YAML; loader returns
    the raw dict with codes intact. Resolution to UUIDs happens in the
    InMemoryBackend at indexing time."""
    e = L4Entity(
        id=uuid4(),
        code="Tcl16",
        display_name="...",
        description="...",
        subtype="action",
        domain="tool_calling",
        l2_targets=(),  # empty; resolution test lives in the backend tests
        l3_mechanisms=(),
        base_severity="S3",
    )
    p = tmp_path / "l4.yaml"
    # Dumping with code-mapped cross-refs requires a code-map; for the
    # round-trip we use a stub mapping {} since cross-refs are empty.
    dump_layer_yaml(p, [e], cross_ref_codes={})
    raw = load_layer_yaml(p, "L4")
    assert raw[0]["code"] == "Tcl16"
    assert raw[0]["base_severity"] == "S3"


def test_load_rejects_layer_mismatch(tmp_path: Path) -> None:
    p = tmp_path / "wrong.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: Tcl16\n"
        "  layer: L4\n"
        "  display_name: x\n"
        "  description: x\n"
        "  subtype: action\n"
        "  domain: tool_calling\n"
    )
    with pytest.raises(TaxonomyValidationError):
        load_layer_yaml(p, "L1")  # asked for L1; file has L4


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyValidationError):
        load_layer_yaml(tmp_path / "does_not_exist.yaml", "L1")


def test_load_empty_yaml(tmp_path: Path) -> None:
    p = tmp_path / "empty.yaml"
    p.write_text("[]\n")
    raw = load_layer_yaml(p, "L1")
    assert raw == []


def test_round_trip_l4_scalar_severity(tmp_path: Path) -> None:
    """Scalar base_severity round-trips unchanged through dump/load."""
    e = L4Entity(
        id=uuid4(),
        code="Rec01",
        display_name="Quality-engagement swap",
        description="...",
        subtype="action",
        domain="recommendation",
        base_severity="S2",
    )
    p = tmp_path / "l4.yaml"
    dump_layer_yaml(p, [e], cross_ref_codes={})
    raw = load_layer_yaml(p, "L4")
    assert raw[0]["base_severity"] == "S2"


def test_round_trip_l4_severity_expr(tmp_path: Path) -> None:
    """SeverityExpr base_severity dumps as a mapping and reloads as SeverityExpr."""
    from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend

    expr = SeverityExpr(
        floor="S1",
        escalations=(Escalation(to="S2", when="pervasive"),),
    )
    e = L4Entity(
        id=uuid4(),
        code="Rec11",
        display_name="Authority leveraging",
        description="...",
        subtype="action",
        domain="recommendation",
        base_severity=expr,
    )
    p = tmp_path / "l4.yaml"
    dump_layer_yaml(p, [e], cross_ref_codes={})
    raw = load_layer_yaml(p, "L4")

    # Verify the YAML emitted a clean mapping, not a Pydantic internal object
    raw_sev = raw[0]["base_severity"]
    assert isinstance(raw_sev, dict), f"expected dict, got {type(raw_sev)}"
    assert raw_sev["floor"] == "S1"
    assert raw_sev["escalations"][0]["to"] == "S2"
    assert raw_sev["escalations"][0]["when"] == "pervasive"

    # Full round-trip via InMemoryBackend
    import yaml

    full_yaml = yaml.safe_dump(
        [
            {
                "id": str(e.id),
                "code": e.code,
                "display_name": e.display_name,
                "description": e.description,
                "subtype": e.subtype,
                "domain": e.domain,
                "base_severity": raw_sev,
            }
        ],
        sort_keys=False,
    )
    reload_path = tmp_path / "l4_recommendation.yaml"
    reload_path.write_text(full_yaml, encoding="utf-8")
    reg = InMemoryBackend.from_yaml_directories(tmp_path)
    loaded = reg.lookup_or_raise("Rec11")
    assert isinstance(loaded, L4Entity)
    assert isinstance(loaded.base_severity, SeverityExpr)
    assert loaded.base_severity.floor == "S1"
    assert loaded.base_severity.escalations[0].to == "S2"
    assert loaded.base_severity.escalations[0].when == "pervasive"
