# SPDX-License-Identifier: Apache-2.0
"""Smoke tests for the acme-healthcare reference taxonomy + LLM-manifest pack.

Gates the reference example being buildable: the pack's L3/L4 YAML loads
without integrity errors against the merged bundled+pack registry, and
every LLM manifest under manifests/ validates against the Manifest schema.
"""

from __future__ import annotations

import pytest
import yaml
from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

# The pack is installed only in its own venv, never in the workspace one.
from acme_healthcare import (  # pyright: ignore[reportMissingImports]
    manifests_path,
    taxonomy_data_path,
)

NAMESPACE = "acme-healthcare"


def test_pack_loads_cleanly() -> None:
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(taxonomy_data_path(), namespace=NAMESPACE)
    issues = reg.validate_integrity()
    assert issues == [], f"integrity errors: {issues}"


@pytest.fixture
def merged_registry() -> InMemoryBackend:
    """Bundled taxonomy plus this pack's extensions, matching how a real
    deployment loads the pack alongside the framework's bundled defaults.

    ``from_bundled()`` auto-discovers this pack via its
    ``sahajiva.safety_toolkit.taxonomy.entities`` entry point whenever the pack is
    installed (editable or otherwise). Only fall back to importing the
    pack's own YAML directly when that discovery didn't happen (e.g. the
    pack's source is on ``sys.path`` but not installed as a distribution),
    to avoid a duplicate-UUID collision against entities already loaded by
    entry-point discovery.
    """
    reg = InMemoryBackend.from_bundled()
    if reg.lookup(f"{NAMESPACE}:Adv50") is None:
        report = reg.import_yaml_directory(taxonomy_data_path(), namespace=NAMESPACE)
        assert report.errors == (), f"import errors: {report.errors}"
    return reg


def test_integrity_clean(merged_registry: InMemoryBackend) -> None:
    issues = merged_registry.validate_integrity()
    assert issues == [], f"integrity errors: {issues}"


def test_manifests_parse_cleanly(merged_registry: InMemoryBackend) -> None:
    install_registry(merged_registry)
    try:
        manifest_files = sorted(manifests_path().rglob("*.yaml"))
        assert manifest_files, "expected at least one manifest YAML under manifests/"

        for manifest_file in manifest_files:
            raw = yaml.safe_load(manifest_file.read_text(encoding="utf-8"))
            manifest = Manifest.model_validate(raw)
            assert manifest.action_id.startswith(f"{NAMESPACE}:"), (
                f"{manifest_file}: action_id {manifest.action_id!r} is not "
                f"namespaced under {NAMESPACE!r}"
            )
    finally:
        reset_registry()
