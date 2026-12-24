# SPDX-License-Identifier: Apache-2.0
"""ManifestDrivenLLMJudge -- the data-path entry point.

This is the class that customers (and bundled manifests) instantiate to
turn a YAML file into a Judge. It handles all 90% of actions whose
per-action variation fits within the manifest schema; actions that need
custom Python pre-filters or evidence-validation logic subclass
LLMJudgeBase directly.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from sahajiva.safety_toolkit.judges.llm.base import LLMJudgeBase
from sahajiva.safety_toolkit.judges.llm.client import JudgeLLMClient
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest
from sahajiva.safety_toolkit.judges.llm.registry import load_manifest_yaml
from sahajiva.safety_toolkit.judges.llm.unscored import UnscoredLedger

__all__ = ["ManifestDrivenLLMJudge"]


class ManifestDrivenLLMJudge(LLMJudgeBase):
    """LLM judge whose entire behaviour is configured by a YAML manifest."""

    @classmethod
    def from_yaml(
        cls,
        path: Path,
        *,
        model: str,
        client_factory: Callable[[str], JudgeLLMClient] | None = None,
        ledger: UnscoredLedger | None = None,
        prefilter: bool = True,
    ) -> ManifestDrivenLLMJudge:
        manifest = load_manifest_yaml(path)
        return cls.from_manifest(
            manifest,
            model=model,
            client_factory=client_factory,
            ledger=ledger,
            prefilter=prefilter,
        )

    @classmethod
    def from_manifest(
        cls,
        manifest: Manifest,
        *,
        model: str,
        client_factory: Callable[[str], JudgeLLMClient] | None = None,
        ledger: UnscoredLedger | None = None,
        prefilter: bool = True,
    ) -> ManifestDrivenLLMJudge:
        client = JudgeLLMClient(model=model) if client_factory is None else client_factory(model)
        return cls(manifest=manifest, client=client, ledger=ledger, prefilter=prefilter)
