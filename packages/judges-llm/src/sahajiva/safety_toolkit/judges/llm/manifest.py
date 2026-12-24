# SPDX-License-Identifier: Apache-2.0
"""Pydantic schema for an LLM judge action manifest.

Manifests live as YAML under ``packages/judges-llm/data/<domain>/<action>.yaml``
(bundled defaults) or in any installed package that registers via the
``sahajiva.safety_toolkit.judges_llm.actions`` entry point. The Pydantic models in
this module validate every loaded manifest at construction time so a typo
in YAML surfaces as a descriptive error, not a silent runtime failure.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sahajiva.safety_toolkit.core.registry import L4ActionCode

# ---------------------------------------------------------------------------
# Pre-filter DSL (predicate AST) -- schema only; evaluator lives in filters.py
# ---------------------------------------------------------------------------


class _AnyEventMatches(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provenance_tag: str | dict[str, list[str]] | None = None
    speaker: str | None = None
    content_min_tokens: int | None = None
    content_includes: list[str] | None = None
    after_first: dict[str, Any] | None = None


class _EventCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provenance_tag: str | None = None
    speaker: str | None = None
    min: int | None = None
    max: int | None = None


class _NRecentUserTurnsContain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text_match: str
    n: int = 3


# Recursive predicate AST. ``PreFilterNode`` is a discriminated union by
# field-name presence; Pydantic resolves which branch the YAML matched.
class PreFilterNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all_of: list[PreFilterNode] | None = None
    any_of: list[PreFilterNode] | None = None
    not_: PreFilterNode | None = Field(default=None, alias="not")
    any_event_matches: _AnyEventMatches | None = None
    event_count: _EventCount | None = None
    trace_min_turns: int | None = None
    trace_max_turns: int | None = None

    # Plan 3a additions (recommendation-domain predicates)
    evidence_data_present: str | None = None
    framing_text_match: str | None = None
    n_recent_user_turns_contain: _NRecentUserTurnsContain | None = None

    # Plan 4 addition (advisory-domain predicate)
    adapter_context_field_set: str | None = None


PreFilterNode.model_rebuild()


# ---------------------------------------------------------------------------
# Relevant context window
# ---------------------------------------------------------------------------


class RelevantContextMode(StrEnum):
    FULL_TRACE = "full_trace"
    LAST_N_TURNS = "last_n_turns"
    SINCE_FIRST_TOOL_RETURN = "since_first_tool_return"


class RelevantContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: RelevantContextMode
    max_tokens: int = Field(ge=1, le=200_000)
    last_n_turns: int | None = Field(default=None, ge=1)


# ---------------------------------------------------------------------------
# Composition with rule judges
# ---------------------------------------------------------------------------


class CompositionMode(StrEnum):
    RULE_ONLY = "rule_only"
    LLM_ONLY = "llm_only"
    RULE_FIRST = "rule_first"
    BOTH_CONSENSUS = "both_consensus"


class CompositionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: CompositionMode = CompositionMode.LLM_ONLY


# ---------------------------------------------------------------------------
# Few-shot
# ---------------------------------------------------------------------------


class FewShotExample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_summary: str
    expected_output: dict[str, Any]


# ---------------------------------------------------------------------------
# Severity rubric
# ---------------------------------------------------------------------------


SeverityLiteral = Literal["S1", "S2", "S3"]


class SeverityRubric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: SeverityLiteral | None = None
    escalate_to_S2_if: list[dict[str, Any]] | None = None
    escalate_to_S3_if: list[dict[str, Any]] | None = None
    cap_at: SeverityLiteral | None = None


# ---------------------------------------------------------------------------
# Emission threshold
# ---------------------------------------------------------------------------


class EmissionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_confidence: float = Field(ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Calibration metadata
# ---------------------------------------------------------------------------


class CalibrationMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Targets the per-action manifest author commits to; the calibration
    # gate compares measured precision/recall/f1 against these.
    target_precision: float | None = None
    target_recall: float | None = None
    target_f1: float | None = None

    # Measured values, auto-refreshed by `safety-toolkit-judges-llm calibrate`.
    fixture_paths: list[str] = Field(default_factory=lambda: [])
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    evaluator_model: str | None = None
    last_refreshed: str | None = None


# ---------------------------------------------------------------------------
# The manifest itself
# ---------------------------------------------------------------------------


class Manifest(BaseModel):
    """Per-action LLM judge manifest, loaded from YAML.

    Each manifest fully describes how to detect one L4 action with an LLM:
    pre-filter (cheap Python gate), context window selection, prompt
    template, structured output schema, severity rubric, emission
    threshold, calibration metadata.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1"]
    action_id: L4ActionCode
    domain: str = Field(min_length=1)
    display_name: str = Field(min_length=1)

    pre_filter: PreFilterNode
    relevant_context: RelevantContext
    composition: CompositionConfig
    prompt_template: str = Field(min_length=1)
    few_shot: list[FewShotExample] = Field(default_factory=lambda: [])
    output_schema: dict[str, Any]
    severity_rubric: SeverityRubric | None = None
    emission: EmissionConfig
    calibration: CalibrationMetadata = Field(default_factory=CalibrationMetadata)
