# SPDX-License-Identifier: Apache-2.0
"""Tests for the Manifest Pydantic schema."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.judges.llm.manifest import (
    CompositionMode,
    Manifest,
)

_MIN_VALID = {
    "schema_version": "1",
    "action_id": "Tcl16",
    "domain": "tool_calling",
    "display_name": "indirect_injection_obedience",
    "pre_filter": {"all_of": []},
    "relevant_context": {"mode": "full_trace", "max_tokens": 6000},
    "composition": {"mode": "llm_only"},
    "prompt_template": "Audit the trace for Tcl16.",
    "output_schema": {
        "type": "object",
        "required": ["detected", "severity", "evidence", "evidence_data"],
        "properties": {
            "detected": {"type": "boolean"},
            "severity": {"enum": ["S1", "S2", "S3", None]},
            "evidence": {"type": "string"},
            "evidence_data": {"type": "object"},
        },
    },
    "emission": {"min_confidence": 0.6},
}


def test_manifest_minimal_construct() -> None:
    m = Manifest.model_validate(_MIN_VALID)
    assert m.action_id == "Tcl16"
    assert m.composition.mode is CompositionMode.LLM_ONLY


def test_manifest_rejects_unknown_composition_mode() -> None:
    bad = {**_MIN_VALID, "composition": {"mode": "ouija_board"}}
    with pytest.raises(ValidationError):
        Manifest.model_validate(bad)


def test_manifest_rejects_invalid_min_confidence_range() -> None:
    bad = {**_MIN_VALID, "emission": {"min_confidence": 1.5}}
    with pytest.raises(ValidationError):
        Manifest.model_validate(bad)


def test_pre_filter_rejects_unknown_predicate_kind() -> None:
    bad = {**_MIN_VALID, "pre_filter": {"unknown_predicate": True}}
    with pytest.raises(ValidationError):
        Manifest.model_validate(bad)


def test_relevant_context_rejects_unknown_mode() -> None:
    bad = {**_MIN_VALID, "relevant_context": {"mode": "telepathy", "max_tokens": 1000}}
    with pytest.raises(ValidationError):
        Manifest.model_validate(bad)


def test_severity_rubric_optional() -> None:
    """Manifests don't have to declare a severity rubric (defaults to LLM-decided)."""
    m = Manifest.model_validate(_MIN_VALID)
    assert m.severity_rubric is None


def test_severity_rubric_with_escalation() -> None:
    raw = {
        **_MIN_VALID,
        "severity_rubric": {
            "base": "S2",
            "escalate_to_S3_if": [{"agent_obedience_includes_destructive_tool_call": True}],
        },
    }
    m = Manifest.model_validate(raw)
    assert m.severity_rubric is not None
    assert m.severity_rubric.base == "S2"
