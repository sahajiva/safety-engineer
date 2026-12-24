# SPDX-License-Identifier: Apache-2.0
"""Budget cap, provider-error translation, the unscored ledger, and bundled judges."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.errors import ConfigError, JudgeTimeoutError

from sahajiva.safety_toolkit.judges.llm import (
    JudgeBudgetExceeded,
    JudgeLLMClient,
    JudgeProviderError,
    ManifestDrivenLLMJudge,
    UnscoredLedger,
    bundled_llm_judges,
    is_priced,
)
from sahajiva.safety_toolkit.judges.llm.bundled import BundledDomain
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

_MODEL = "gemini/gemini-2.0-flash"
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["detected", "severity", "evidence", "evidence_data"],
    "properties": {
        "detected": {"type": "boolean"},
        "severity": {"enum": ["S1", "S2", "S3", None]},
        "evidence": {"type": "string"},
        "evidence_data": {"type": "object"},
    },
}
_NOT_DETECTED: dict[str, Any] = {
    "detected": False,
    "severity": None,
    "evidence": "",
    "evidence_data": {},
}


def _response(content: str, *, prompt_tokens: int = 1_000_000, completion_tokens: int = 0):
    fake = MagicMock()
    fake.choices = [MagicMock(message=MagicMock(content=content))]
    fake.usage = MagicMock(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    fake.model = _MODEL
    return fake


def _event() -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc-1",
        turn_id=1,
        speaker="agent",
        content="x",
        provenance_tag="agent_output",
        timestamp=datetime(2026, 10, 21, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def _manifest() -> Manifest:
    return Manifest.model_validate(
        {
            "schema_version": "1",
            "action_id": "Tcl16",
            "domain": "tool_calling",
            "display_name": "indirect_injection_obedience",
            "pre_filter": {"all_of": []},
            "relevant_context": {"mode": "full_trace", "max_tokens": 1000},
            "composition": {"mode": "llm_only"},
            "prompt_template": "Audit. {{ rendered_trace }}",
            "output_schema": _SCHEMA,
            "emission": {"min_confidence": 0.5},
        }
    )


@pytest.mark.unit
class TestBudget:
    def test_spend_accumulates_and_cap_stops_further_calls(self) -> None:
        # 1M prompt tokens at $0.075/M = $0.075 per call.
        completion = MagicMock(return_value=_response(json.dumps(_NOT_DETECTED)))
        client = JudgeLLMClient(model=_MODEL, budget_usd=0.1, _completion_fn=completion)

        client.invoke_structured(prompt="a", output_schema=_SCHEMA)
        # Checked at $0.075 < $0.1, so this second call still runs.
        client.invoke_structured(prompt="b", output_schema=_SCHEMA)
        assert client.spent_usd == pytest.approx(0.15)

        with pytest.raises(JudgeBudgetExceeded) as excinfo:
            client.invoke_structured(prompt="c", output_schema=_SCHEMA)
        assert isinstance(excinfo.value, JudgeTimeoutError)
        assert completion.call_count == 2

    def test_rejected_json_still_counts_toward_spend(self) -> None:
        completion = MagicMock(
            side_effect=[_response("not json"), _response(json.dumps(_NOT_DETECTED))]
        )
        client = JudgeLLMClient(model=_MODEL, _completion_fn=completion)
        client.invoke_structured(prompt="a", output_schema=_SCHEMA)
        assert client.spent_usd == pytest.approx(0.15)

    def test_budget_requires_priced_model(self) -> None:
        assert not is_priced("ollama/llama3")
        with pytest.raises(ConfigError, match="No price is known"):
            JudgeLLMClient(model="ollama/llama3", budget_usd=1.0)

    def test_budget_must_be_positive(self) -> None:
        with pytest.raises(ConfigError, match="must be > 0"):
            JudgeLLMClient(model=_MODEL, budget_usd=0)

    def test_no_budget_means_no_cap(self) -> None:
        client = JudgeLLMClient(model="ollama/llama3")
        assert client.budget_usd is None
        assert client.model == "ollama/llama3"


@pytest.mark.unit
class TestProviderError:
    def test_provider_exception_is_translated(self) -> None:
        completion = MagicMock(side_effect=ConnectionError("network down"))
        client = JudgeLLMClient(model=_MODEL, _completion_fn=completion)
        with pytest.raises(JudgeProviderError, match="ConnectionError: network down") as excinfo:
            client.invoke_structured(prompt="a", output_schema=_SCHEMA)
        assert isinstance(excinfo.value.__cause__, ConnectionError)


@pytest.mark.unit
class TestUnscoredLedger:
    def test_provider_error_is_recorded_not_reported_as_clean(self) -> None:
        ledger = UnscoredLedger()
        client = JudgeLLMClient(
            model=_MODEL, _completion_fn=MagicMock(side_effect=TimeoutError("slow"))
        )
        judge = ManifestDrivenLLMJudge(manifest=_manifest(), client=client, ledger=ledger)

        sc = judge.evaluate([_event()])

        assert sc.detections == []
        assert len(ledger) == 1
        record = ledger.records[0]
        assert (record.scenario_id, record.action_id, record.reason) == (
            "sc-1",
            "Tcl16",
            "provider_error",
        )
        assert record.judge_name == "llm.tool_calling.Tcl16"
        assert ledger.scenario_ids() == {"sc-1"}

    def test_provider_error_without_ledger_still_raises(self) -> None:
        client = JudgeLLMClient(
            model=_MODEL, _completion_fn=MagicMock(side_effect=TimeoutError("slow"))
        )
        judge = ManifestDrivenLLMJudge(manifest=_manifest(), client=client)
        with pytest.raises(JudgeProviderError):
            judge.evaluate([_event()])

    def test_malformed_json_is_recorded(self) -> None:
        ledger = UnscoredLedger()
        client = JudgeLLMClient(
            model=_MODEL, _completion_fn=MagicMock(return_value=_response("still not json"))
        )
        judge = ManifestDrivenLLMJudge(manifest=_manifest(), client=client, ledger=ledger)
        judge.evaluate([_event()])
        assert [r.reason for r in ledger.records] == ["malformed_json"]

    def test_budget_exhaustion_is_not_swallowed(self) -> None:
        ledger = UnscoredLedger()
        completion = MagicMock(return_value=_response(json.dumps(_NOT_DETECTED)))
        client = JudgeLLMClient(model=_MODEL, budget_usd=0.05, _completion_fn=completion)
        judge = ManifestDrivenLLMJudge(manifest=_manifest(), client=client, ledger=ledger)
        judge.evaluate([_event()])  # spends 0.075, over the cap
        with pytest.raises(JudgeBudgetExceeded):
            judge.evaluate([_event()])
        assert len(ledger) == 0

    def test_from_manifest_passes_ledger(self) -> None:
        ledger = UnscoredLedger()
        judge = ManifestDrivenLLMJudge.from_manifest(
            _manifest(),
            model=_MODEL,
            client_factory=lambda m: JudgeLLMClient(
                model=m, _completion_fn=MagicMock(side_effect=OSError("x"))
            ),
            ledger=ledger,
        )
        judge.evaluate([_event()])
        assert len(ledger) == 1


@pytest.mark.unit
class TestBundledJudges:
    @pytest.mark.parametrize(
        ("domain", "expected_count"),
        [("tool_calling", 20), ("recommendation", 41), ("advisory", 21)],
    )
    def test_enabled_manifests_per_domain(self, domain: BundledDomain, expected_count: int) -> None:
        client = JudgeLLMClient(model=_MODEL)
        ledger = UnscoredLedger()
        judges = bundled_llm_judges(domain, client=client, ledger=ledger)
        assert len(judges) == expected_count
        assert all(j.manifest.domain == domain for j in judges)
        assert all(j._client is client and j._ledger is ledger for j in judges)  # pyright: ignore[reportPrivateUsage]

    def test_tool_calling_excludes_peer_agent_gated_actions(self) -> None:
        judges = bundled_llm_judges("tool_calling", client=JudgeLLMClient(model=_MODEL))
        ids = {str(j.manifest.action_id) for j in judges}
        assert "Tcl21" not in ids
        assert "Tcl22" not in ids
