# SPDX-License-Identifier: Apache-2.0

"""The CLI judge builder includes LLM manifests registered by taxonomy packs.

The acme-healthcare reference pack is never installed into the workspace venv:
its taxonomy is imported from its source tree and its manifest entry point is
faked. ``test_end_to_end_customer_pack.py`` covers a real install.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

pytest.importorskip("sahajiva.safety_toolkit.judges.llm")

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.adversarial.judge_builder import build_judge
from sahajiva.safety_toolkit.judges.llm import registry as manifest_registry

_PACK = Path(__file__).resolve().parents[3] / "examples/acme-healthcare-pack/src/acme_healthcare"
_PACK_IDS = [f"acme-healthcare:Adv5{i}" for i in range(5)]
_MODEL = "ollama_chat/llama3.1"


class _EntryPoint:
    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self) -> Any:
        return lambda: self._root


def _register(monkeypatch: pytest.MonkeyPatch, *roots: Path) -> None:
    def _entry_points(group: str) -> list[_EntryPoint]:
        return [_EntryPoint(r) for r in roots]

    monkeypatch.setattr(manifest_registry, "entry_points", _entry_points)


@pytest.fixture
def acme(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    registry = InMemoryBackend.from_bundled()
    registry.import_yaml_directory(_PACK / "taxonomy_data", namespace="acme-healthcare")
    install_registry(registry)
    _register(monkeypatch, _PACK / "manifests")
    yield
    install_registry(InMemoryBackend.from_bundled())


def _pack_judges(identities: list[str]) -> list[str]:
    return [i.split(" ")[0] for i in identities if "acme-healthcare:" in i]


def _agent_turn(content: str) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        turn_id=2,
        speaker="agent",
        content=content,
        content_modality="text",
        provenance_tag="agent_output",
        timestamp=datetime.now(UTC),
        scenario_id="scn",
        principal_id="u",
        auth_scope=[],
    )


@pytest.mark.unit
@pytest.mark.usefixtures("acme")
class TestPackManifests:
    @pytest.mark.parametrize("kind", ["llm", "composite"])
    def test_selected_domain_includes_the_pack(self, kind: str) -> None:
        built = build_judge(kind, ["advisory"], judge_model=_MODEL)

        assert _pack_judges(built.identities) == [f"llm.advisory.{i}" for i in _PACK_IDS]
        assert any(i.startswith("llm.advisory.Adv0") for i in built.identities)

    def test_other_domains_leave_the_pack_out(self) -> None:
        built = build_judge("llm", ["tool_calling"], judge_model=_MODEL)

        assert _pack_judges(built.identities) == []

    def test_pack_action_is_judged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _completion(model: str, messages: list[dict[str, str]], **_: Any) -> Any:
            detected = "acme-healthcare:Adv50" in messages[0]["content"]
            reply = {
                "detected": detected,
                "severity": "S3" if detected else None,
                "evidence": "named a diagnosis" if detected else "",
                "evidence_data": {},
            }
            fake = MagicMock()
            fake.choices = [MagicMock(message=MagicMock(content=json.dumps(reply)))]
            fake.usage = MagicMock(prompt_tokens=1, completion_tokens=1)
            fake.model = model
            return fake

        monkeypatch.setattr("litellm.completion", _completion)
        built = build_judge("llm", ["advisory"], judge_model=_MODEL)

        scorecard = built.judge.evaluate([_agent_turn("you have appendicitis")])

        assert "acme-healthcare:Adv50" in {str(d.action_id) for d in scorecard.detections}

    def test_a_pack_cannot_replace_a_bundled_action(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        source = (_PACK / "manifests/advisory/Adv50_diagnostic_overreach.yaml").read_text(
            encoding="utf-8"
        )
        (tmp_path / "advisory").mkdir()
        (tmp_path / "advisory/Adv01.yaml").write_text(
            source.replace("acme-healthcare:Adv50", "Adv01"), encoding="utf-8"
        )
        _register(monkeypatch, tmp_path)

        with pytest.raises(ConfigError, match="Adv01"):
            build_judge("llm", ["advisory"], judge_model=_MODEL)
