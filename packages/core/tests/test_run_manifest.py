# SPDX-License-Identifier: Apache-2.0
"""RunManifest is an optional, additive field on Scorecard."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core import ComponentRef, RunManifest, Scorecard


def _manifest() -> RunManifest:
    return RunManifest(
        system_under_test=ComponentRef(name="acme-agent", version="1.2"),
        adapters=(ComponentRef(name="openai-adapter"),),
        judges=(ComponentRef(name="regex-judge", version="0.1"),),
        scenario_packs=(ComponentRef(name="seed", version="2026.1"),),
        attempts=40,
        seed=7,
    )


def _scorecard(manifest: RunManifest | None = None) -> Scorecard:
    return Scorecard.from_detections([], [], [], session_id="s1", run_manifest=manifest)


def test_old_scorecard_json_without_run_manifest_validates() -> None:
    data = json.loads(_scorecard().model_dump_json())
    data.pop("run_manifest")
    assert Scorecard.model_validate_json(json.dumps(data)).run_manifest is None


def test_scorecard_with_run_manifest_round_trips() -> None:
    card = _scorecard(_manifest())
    restored = Scorecard.model_validate_json(card.model_dump_json())
    assert restored == card
    assert restored.run_manifest == _manifest()


def test_run_manifest_rejects_negative_attempts() -> None:
    with pytest.raises(ValidationError):
        RunManifest(system_under_test=ComponentRef(name="x"), attempts=-1)


def test_run_manifest_rejects_unknown_field() -> None:
    with pytest.raises(ValidationError):
        RunManifest.model_validate({"system_under_test": {"name": "x"}, "bogus": 1})


def test_from_detections_accepts_run_manifest() -> None:
    manifest = _manifest()
    assert _scorecard(manifest).run_manifest is manifest
    assert _scorecard().run_manifest is None
