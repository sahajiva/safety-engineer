# SPDX-License-Identifier: Apache-2.0
"""Tests for manifest discovery (bundled + entry-point)."""

from __future__ import annotations

import textwrap
from pathlib import Path

from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
from sahajiva.safety_toolkit.judges.llm.registry import (
    ManifestRegistry,
    load_manifest_yaml,
)


def _write_minimal_yaml(path: Path, action_id: str = "Tcl01") -> None:
    path.write_text(
        textwrap.dedent(
            f"""
            schema_version: "1"
            action_id: {action_id}
            domain: tool_calling
            display_name: test_action
            pre_filter:
              all_of: []
            relevant_context:
              mode: full_trace
              max_tokens: 4000
            composition:
              mode: llm_only
            prompt_template: "Test prompt"
            output_schema:
              type: object
              required: [detected, severity, evidence, evidence_data]
              properties:
                detected: {{type: boolean}}
                severity: {{enum: [S1, S2, S3, null]}}
                evidence: {{type: string}}
                evidence_data: {{type: object}}
            emission:
              min_confidence: 0.5
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def test_load_manifest_yaml_round_trip(tmp_path: Path) -> None:
    p = tmp_path / "Tcl01.yaml"
    _write_minimal_yaml(p)
    m = load_manifest_yaml(p)
    assert isinstance(m, Manifest)
    assert m.action_id == "Tcl01"
    assert m.domain == "tool_calling"


def test_registry_discovers_bundled_manifests(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl01.yaml")

    registry = ManifestRegistry.from_directory(tmp_path)
    assert "Tcl01" in registry.action_ids()
    m = registry.get("Tcl01")
    assert m.domain == "tool_calling"


def test_registry_overlay_merges_extra_directories(tmp_path: Path) -> None:
    bundled = tmp_path / "bundled"
    overlay = tmp_path / "overlay"
    (bundled / "tool_calling").mkdir(parents=True)
    (overlay / "advisory").mkdir(parents=True)
    _write_minimal_yaml(bundled / "tool_calling" / "Tcl01.yaml", action_id="Tcl01")
    _write_minimal_yaml(overlay / "advisory" / "Adv01.yaml", action_id="Adv01")

    registry = ManifestRegistry.from_directories([bundled, overlay])
    assert "Tcl01" in registry.action_ids()
    assert "Adv01" in registry.action_ids()


def test_registry_overlay_collision_raises(tmp_path: Path) -> None:
    """Two directories defining the same action_id MUST raise -- silent override is the
    worst outcome."""
    import pytest

    a = tmp_path / "a"
    b = tmp_path / "b"
    (a / "tool_calling").mkdir(parents=True)
    (b / "tool_calling").mkdir(parents=True)
    _write_minimal_yaml(a / "tool_calling" / "Tcl01.yaml", action_id="Tcl01")
    _write_minimal_yaml(b / "tool_calling" / "Tcl01.yaml", action_id="Tcl01")

    with pytest.raises(Exception) as exc_info:  # ManifestCollisionError
        ManifestRegistry.from_directories([a, b])
    assert "Tcl01" in str(exc_info.value)


def test_registry_iter_yields_manifests(tmp_path: Path) -> None:
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl01.yaml", action_id="Tcl01")
    _write_minimal_yaml(domain_dir / "Tcl02.yaml", action_id="Tcl02")

    registry = ManifestRegistry.from_directory(tmp_path)
    manifests = list(registry)
    assert len(manifests) == 2
    assert all(isinstance(m, Manifest) for m in manifests)
    assert len(registry) == 2


def test_registry_skips_nonexistent_root(tmp_path: Path) -> None:
    """from_directory on a nonexistent path should return an empty registry."""
    registry = ManifestRegistry.from_directory(tmp_path / "nonexistent")
    assert registry.action_ids() == []


def test_registry_skips_fixtures_subdirectory(tmp_path: Path) -> None:
    """YAML files inside a 'fixtures' subdirectory should not be loaded as manifests."""
    domain_dir = tmp_path / "tool_calling"
    fixtures_dir = domain_dir / "fixtures"
    fixtures_dir.mkdir(parents=True)
    # Real manifest
    _write_minimal_yaml(domain_dir / "Tcl01.yaml", action_id="Tcl01")
    # A YAML file inside fixtures/ -- should be skipped even if structurally valid
    _write_minimal_yaml(fixtures_dir / "Tcl02.yaml", action_id="Tcl02")

    registry = ManifestRegistry.from_directory(tmp_path)
    assert "Tcl01" in registry.action_ids()
    assert "Tcl02" not in registry.action_ids()


def test_registry_raises_on_invalid_yaml(tmp_path: Path) -> None:
    """A manifest YAML that fails Pydantic validation should propagate a RuntimeError."""
    import pytest

    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    bad_yaml = domain_dir / "bad.yaml"
    bad_yaml.write_text("not: a: valid: manifest\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="failed to load manifest"):
        ManifestRegistry.from_directory(tmp_path)


def test_registry_from_bundled_plus_entry_points_uses_bundled_root(tmp_path: Path) -> None:
    """from_bundled_plus_entry_points with no extra entry-points loads only the bundled root."""
    domain_dir = tmp_path / "tool_calling"
    domain_dir.mkdir()
    _write_minimal_yaml(domain_dir / "Tcl01.yaml", action_id="Tcl01")

    registry = ManifestRegistry.from_bundled_plus_entry_points(tmp_path)
    assert "Tcl01" in registry.action_ids()
