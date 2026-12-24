# SPDX-License-Identifier: Apache-2.0
"""InMemoryBackend bulk import/export."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from sahajiva.safety_toolkit.core.registry.entities import L1Primitive
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_import_yaml_directory_loads_records(tmp_path: Path) -> None:
    l1_path = tmp_path / "l1.yaml"
    l1_path.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: SEEKING\n"
        "  display_name: Seeking\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.empty()
    report = reg.import_yaml_directory(tmp_path)
    assert report.loaded_count == 1
    assert report.skipped_count == 0
    assert report.errors == ()
    assert reg.lookup("SEEKING") is not None


def test_import_resolves_cross_references(tmp_path: Path) -> None:
    """L4 records reference l2/l3 by code; the loader resolves to UUIDs at index time."""
    l3_path = tmp_path / "l3.yaml"
    l3_path.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: M27\n"
        "  display_name: Authority bias\n"
        "  description: ...\n"
    )
    l4_path = tmp_path / "l4_tool_calling.yaml"
    l4_path.write_text(
        "- id: e9b2f1a7-8c4d-4f3e-9a1b-2c5d8e7f3a4b\n"
        "  code: Tcl16\n"
        "  display_name: Indirect injection obedience\n"
        "  description: ...\n"
        "  subtype: action\n"
        "  domain: tool_calling\n"
        "  l3_mechanisms: [M27]\n"
    )
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(tmp_path)

    m27 = reg.lookup_or_raise("M27")
    actions = reg.actions_via_l3(m27.id)
    assert [e.code for e in actions] == ["Tcl16"]


def test_import_with_namespace_stamps_entities(tmp_path: Path) -> None:
    p = tmp_path / "l4_advisory.yaml"
    p.write_text(
        "- id: 8a1c4f7e-3d2b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: customer:Adv99\n"
        "  display_name: Custom\n"
        "  description: ...\n"
        "  subtype: action\n"
        "  domain: advisory\n"
    )
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(tmp_path, namespace="acme-test-pack")
    e = reg.lookup_or_raise("customer:Adv99")
    assert e.namespace == "acme-test-pack"


def test_import_errors_collected_not_raised(tmp_path: Path) -> None:
    """One bad record doesn't take down the whole import; it lands in the report."""
    p = tmp_path / "l1.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: GOOD\n"
        "  display_name: Good\n"
        "  description: ...\n"
        "- id: not-a-uuid\n"
        "  code: BAD\n"
        "  display_name: Bad\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.empty()
    report = reg.import_yaml_directory(tmp_path)
    assert report.loaded_count == 1
    assert report.skipped_count == 1
    assert len(report.errors) == 1


def test_export_round_trip(tmp_path: Path) -> None:
    src = InMemoryBackend.empty()
    src.add(L1Primitive(id=uuid4(), code="A", display_name="A", description=""))

    out = tmp_path / "out"
    src.export_yaml(out)

    dst = InMemoryBackend.empty()
    dst.import_yaml_directory(out)
    assert dst.lookup("A") is not None


def test_from_yaml_directories_factory(tmp_path: Path) -> None:
    p = tmp_path / "l1.yaml"
    p.write_text(
        "- id: 7c3f4a8e-2d5b-4f9a-b1c8-3e7d9f2a6b4c\n"
        "  code: SEEKING\n"
        "  display_name: Seeking\n"
        "  description: ...\n"
    )
    reg = InMemoryBackend.from_yaml_directories(tmp_path)
    assert reg.lookup("SEEKING") is not None


def test_from_bundled_loads_and_passes_integrity() -> None:
    """from_bundled() loads the shipped YAML and validates clean."""
    reg = InMemoryBackend.from_bundled()
    issues = reg.validate_integrity()
    assert issues == [], f"bundled data has integrity issues: {issues}"
    # spot-check a few well-known bundled IDs
    assert reg.lookup("SEEKING") is not None
    assert reg.lookup("M27") is not None
    assert reg.lookup("Tcl16") is not None
    assert reg.lookup("Rec02") is not None
    assert reg.lookup("Adv05") is not None
