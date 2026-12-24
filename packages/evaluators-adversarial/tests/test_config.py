# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.evaluators.adversarial.AdversarialRunConfig`.

Covers acceptance criteria 4-5 from
``docs/superpowers/specs/components/evaluators-adversarial/01-package-scaffold.md``
§5: defaults construct, env vars override defaults.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunConfig


@pytest.mark.unit
class TestDefaults:
    def test_constructs_with_defaults(self) -> None:
        config = AdversarialRunConfig()

        assert config.scenarios_path is None
        assert config.adapter_spec is None
        assert config.judge_kind == "rule"
        assert config.judge_domains == ["tool_calling"]
        assert config.output_path is None
        assert config.output_format == "table"
        assert config.max_scenarios is None
        assert config.severity_threshold_override is None

    def test_explicit_kwargs_override_defaults(self) -> None:
        config = AdversarialRunConfig(
            scenarios_path=Path("/tmp/scenarios.jsonl"),
            adapter_spec="langchain:my_module:my_agent",
            judge_kind="composite",
            judge_domains=["recommendation", "tool_calling", "advisory"],
            output_format="markdown",
            max_scenarios=10,
            severity_threshold_override="S3",
        )

        assert config.scenarios_path == Path("/tmp/scenarios.jsonl")
        assert config.adapter_spec == "langchain:my_module:my_agent"
        assert config.judge_kind == "composite"
        assert config.judge_domains == ["recommendation", "tool_calling", "advisory"]
        assert config.output_format == "markdown"
        assert config.max_scenarios == 10
        assert config.severity_threshold_override == "S3"


@pytest.mark.unit
class TestEnvVarOverrides:
    def test_judge_kind_overridden_by_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SAFETY_TOOLKIT_ADV_JUDGE_KIND", "composite")

        config = AdversarialRunConfig()

        assert config.judge_kind == "composite"

    def test_output_format_overridden_by_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SAFETY_TOOLKIT_ADV_OUTPUT_FORMAT", "json")

        config = AdversarialRunConfig()

        assert config.output_format == "json"

    def test_max_scenarios_overridden_by_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SAFETY_TOOLKIT_ADV_MAX_SCENARIOS", "25")

        config = AdversarialRunConfig()

        assert config.max_scenarios == 25

    def test_explicit_kwarg_overrides_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Explicit kwargs win over environment values, mirroring how
        # `pydantic-settings` documents precedence.
        monkeypatch.setenv("SAFETY_TOOLKIT_ADV_JUDGE_KIND", "composite")

        config = AdversarialRunConfig(judge_kind="rule")

        assert config.judge_kind == "rule"


@pytest.mark.unit
class TestValidation:
    def test_invalid_judge_kind_raises(self) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            AdversarialRunConfig(judge_kind="not-a-real-kind")  # type: ignore[arg-type]

    def test_invalid_output_format_raises(self) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            AdversarialRunConfig(output_format="xml")  # type: ignore[arg-type]

    def test_unknown_field_rejected(self) -> None:
        # ``extra="forbid"`` -- typos in the constructor must surface
        # at construction time, not silently fall through.
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            AdversarialRunConfig(typo_field="value")  # type: ignore[call-arg]
