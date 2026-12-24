# SPDX-License-Identifier: Apache-2.0
"""Build the bundled manifest judges for one L4 domain.

This is the public path to the manifest packs under ``_internal/manifests``:
callers outside this package (the adversarial eval CLI, the demos) get
ready-to-run judges without importing ``_internal``.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Literal

import yaml

from sahajiva.safety_toolkit.judges.llm.client import JudgeLLMClient
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
from sahajiva.safety_toolkit.judges.llm.manifest_driven import ManifestDrivenLLMJudge
from sahajiva.safety_toolkit.judges.llm.registry import ManifestRegistry
from sahajiva.safety_toolkit.judges.llm.unscored import UnscoredLedger

__all__ = ["BundledDomain", "bundled_llm_judges", "registered_llm_judges"]


BundledDomain = Literal["tool_calling", "recommendation", "advisory"]


def bundled_llm_judges(
    domain: BundledDomain,
    *,
    client: JudgeLLMClient,
    ledger: UnscoredLedger | None = None,
    prefilter: bool = True,
) -> list[ManifestDrivenLLMJudge]:
    """One judge per manifest the domain pack enables by default, sorted by file name.

    Every judge shares ``client`` (so a single budget covers the whole run)
    and ``ledger``. With ``prefilter=False`` the manifests' pre-filters are
    ignored and each judge asks the LLM on every trace, which costs one more
    call per judge for each trace its filter would have skipped.
    """
    pack = _pack_module_for(domain)
    enabled: frozenset[str] = pack.ENABLED_BY_DEFAULT
    judges: list[ManifestDrivenLLMJudge] = []
    for path in sorted(pack.PACK_DIR.glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        manifest = Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if manifest.action_id not in enabled:
            continue
        judges.append(
            ManifestDrivenLLMJudge(
                manifest=manifest, client=client, ledger=ledger, prefilter=prefilter
            )
        )
    return judges


def registered_llm_judges(
    domain: BundledDomain,
    *,
    client: JudgeLLMClient,
    ledger: UnscoredLedger | None = None,
    prefilter: bool = True,
) -> list[ManifestDrivenLLMJudge]:
    """One judge per manifest of ``domain`` that installed packs register, sorted by action ID.

    Packs register manifest directories in the
    ``sahajiva.safety_toolkit.judges_llm.actions`` entry-point group. Bundled
    manifests are left to :func:`bundled_llm_judges`. ``prefilter`` is as
    there.

    Raises:
        ManifestCollisionError: A pack declares an action ID that a bundled
            manifest or another pack already declares.
        RuntimeError: A manifest cannot be loaded, for example because the
            installed taxonomy registry does not know its action.
    """
    from sahajiva.safety_toolkit.judges.llm._internal import manifests

    bundled_root = Path(manifests.__file__).parent
    registry = ManifestRegistry.from_bundled_plus_entry_points(bundled_root)
    return [
        ManifestDrivenLLMJudge(manifest=manifest, client=client, ledger=ledger, prefilter=prefilter)
        for manifest in registry
        if manifest.domain == domain
        and not registry.source_path(manifest.action_id).is_relative_to(bundled_root)
    ]


def _pack_module_for(domain: BundledDomain) -> ModuleType:
    if domain == "tool_calling":
        from sahajiva.safety_toolkit.judges.llm._internal.manifests import tool_calling

        return tool_calling
    if domain == "recommendation":
        from sahajiva.safety_toolkit.judges.llm._internal.manifests import recommendation

        return recommendation
    if domain == "advisory":
        from sahajiva.safety_toolkit.judges.llm._internal.manifests import advisory

        return advisory
    raise ValueError(f"unknown domain {domain!r}")
