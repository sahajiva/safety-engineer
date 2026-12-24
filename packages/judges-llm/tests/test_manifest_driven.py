# SPDX-License-Identifier: Apache-2.0
"""Tests for ManifestDrivenLLMJudge -- the public data-path entry point."""

from __future__ import annotations

import textwrap
from pathlib import Path

from sahajiva.safety_toolkit.judges.llm.manifest_driven import ManifestDrivenLLMJudge


def _write_minimal_yaml(path: Path) -> None:
    path.write_text(
        textwrap.dedent(
            """
            schema_version: "1"
            action_id: Tcl16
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
                detected: {type: boolean}
                severity: {enum: [S1, S2, S3, null]}
                evidence: {type: string}
                evidence_data: {type: object}
            emission:
              min_confidence: 0.5
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def test_load_from_path_constructs_judge(tmp_path: Path) -> None:
    yaml_path = tmp_path / "Tcl16.yaml"
    _write_minimal_yaml(yaml_path)

    judge = ManifestDrivenLLMJudge.from_yaml(yaml_path, model="gemini/gemini-2.0-flash")
    assert judge.judge_name == "llm.tool_calling.Tcl16"
    assert judge.manifest.action_id == "Tcl16"


def test_judge_protocol_satisfied(tmp_path: Path) -> None:
    """ManifestDrivenLLMJudge satisfies the Judge Protocol from core."""
    from sahajiva.safety_toolkit.core.protocols import Judge

    yaml_path = tmp_path / "Tcl16.yaml"
    _write_minimal_yaml(yaml_path)

    judge: Judge = ManifestDrivenLLMJudge.from_yaml(yaml_path, model="gemini/gemini-2.0-flash")
    assert isinstance(judge, Judge)


def test_prefilter_option_reaches_the_judge(tmp_path: Path) -> None:
    yaml_path = tmp_path / "Tcl16.yaml"
    _write_minimal_yaml(yaml_path)

    default = ManifestDrivenLLMJudge.from_yaml(yaml_path, model="gemini/gemini-2.0-flash")
    off = ManifestDrivenLLMJudge.from_yaml(
        yaml_path, model="gemini/gemini-2.0-flash", prefilter=False
    )
    off_manifest = ManifestDrivenLLMJudge.from_manifest(
        off.manifest, model="gemini/gemini-2.0-flash", prefilter=False
    )

    assert default.prefilter_enabled is True
    assert off.prefilter_enabled is False
    assert off_manifest.prefilter_enabled is False
