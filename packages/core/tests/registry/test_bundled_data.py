# SPDX-License-Identifier: Apache-2.0
"""Integrity test for the bundled taxonomy YAML.

Asserts:
- All six bundled YAML files load cleanly via from_bundled().
- The per-layer counts match what's shipped.
- validate_integrity() returns no issues (no orphan cross-references).
- No record carries a placeholder display_name or description.
"""

from __future__ import annotations

from pathlib import Path

from sahajiva.safety_toolkit.core.registry.entities import L4Entity
from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend


def test_all_bundled_yaml_files_load() -> None:
    reg = InMemoryBackend.from_bundled()
    assert sum(1 for _ in reg.iter_all()) > 0


def test_bundled_passes_integrity() -> None:
    reg = InMemoryBackend.from_bundled()
    issues = reg.validate_integrity()
    assert issues == [], f"bundled data has integrity issues: {issues}"


def test_bundled_layer_counts_match_expected() -> None:
    reg = InMemoryBackend.from_bundled()
    assert sum(1 for _ in reg.iter_layer("L1")) == 11
    assert sum(1 for _ in reg.iter_layer("L2")) == 62
    assert sum(1 for _ in reg.iter_layer("L3")) == 43
    assert sum(1 for _ in reg.iter_layer("L4")) == 129


def test_bundled_l4_domain_counts() -> None:
    reg = InMemoryBackend.from_bundled()
    assert sum(1 for _ in reg.iter_l4_domain("recommendation")) == 55
    assert sum(1 for _ in reg.iter_l4_domain("tool_calling")) == 38
    assert sum(1 for _ in reg.iter_l4_domain("advisory")) == 36


def test_no_placeholder_display_names() -> None:
    reg = InMemoryBackend.from_bundled()
    bad = [e.code for e in reg.iter_all() if e.display_name in ("...", "")]
    assert not bad, f"placeholder display_name on: {bad[:10]}"


def test_no_placeholder_descriptions() -> None:
    reg = InMemoryBackend.from_bundled()
    bad = [e.code for e in reg.iter_all() if e.description in ("...", "")]
    assert not bad, f"placeholder description on: {bad[:10]}"


def test_l4_actions_have_base_severity() -> None:
    reg = InMemoryBackend.from_bundled()
    missing: list[str] = []
    for e in reg.iter_layer("L4"):
        if not isinstance(e, L4Entity):
            continue
        if e.subtype == "action" and e.base_severity is None:
            missing.append(e.code)
    assert not missing, f"L4 actions missing base_severity: {missing[:10]}"


def test_l4_actions_severity_round_trip(tmp_path: Path) -> None:
    """Export the bundled registry, reimport, and assert every L4 action's
    base_severity is identical (scalar or SeverityExpr)."""
    src = InMemoryBackend.from_bundled()
    src.export_yaml(tmp_path)
    dst = InMemoryBackend.empty()
    dst.import_yaml_directory(tmp_path)

    for e in src.iter_layer("L4"):
        if not isinstance(e, L4Entity) or e.subtype != "action":
            continue
        dst_e = dst.lookup_or_raise(e.code)
        assert isinstance(dst_e, L4Entity)
        assert dst_e.base_severity == e.base_severity, (
            f"{e.code}: src={e.base_severity!r} dst={dst_e.base_severity!r}"
        )
