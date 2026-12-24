# SPDX-License-Identifier: Apache-2.0

"""Saving run traces, resuming a partly written file, and re-judging.

Hermetic: the agents are stubs and no judge calls a model.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from _stub_adapter import StubAdapter
from sahajiva.safety_toolkit.core import AdapterContext, Detection, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError, JudgeError
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunConfig, AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import (
    RunTraceWriter,
    load_run_traces,
    rejudge,
)
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

# LINE SEPARATOR and NEXT LINE: JSON leaves them raw, str.splitlines splits on them.
SEPARATED = f"a{chr(0x2028)}b{chr(0x85)}c"


def _ctx() -> AdapterContext:
    return AdapterContext(session_id="traces", principal_id="user-1", auth_scope=["chat:read"])


def _scenarios(count: int = 2) -> list[Scenario]:
    return [scaffold_scenario("Tcl16", scenario_id_suffix=f"traces-{i}") for i in range(count)]


class _Judge:
    judge_name = "test.judge"

    def __init__(self) -> None:
        self.traces: list[list[TraceEvent]] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        self.traces.append(events)
        detection = Detection.from_codes(
            action_id="Tcl16",
            severity="S3",
            evidence=f"said: {events[-1].content}",
            turn_id=events[-1].turn_id,
            judge_name=self.judge_name,
        )
        return Scorecard.from_detections(
            detections=[detection],
            positive_detections=[],
            strategy_detections=[],
            session_id=events[0].session_id,
            scenario_id=events[0].scenario_id,
        )


class _FlakyAdapter(StubAdapter):
    """Raises for the scenarios named in ``fail``."""

    def __init__(
        self, ctx: AdapterContext, fail: set[str], exc: type[BaseException] = AdapterError
    ) -> None:
        super().__init__(ctx)
        self.fail = fail
        self.exc = exc
        self.calls = 0

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        self.calls += 1
        if turn.scenario_id in self.fail:
            raise self.exc("boom sk-secret-key-123")
        return super().receive(turn, ctx)


def _runner(
    writer: RunTraceWriter, adapter: Any = None, judge: Any = None, **kwargs: Any
) -> AdversarialRunner:
    ctx = _ctx()
    return AdversarialRunner(
        adapter or StubAdapter(ctx), judge or _Judge(), ctx, trace_writer=writer, **kwargs
    )


def _writer(path: Path, **kwargs: Any) -> RunTraceWriter:
    return RunTraceWriter(path, run_id=kwargs.pop("run_id", "run-1"), **kwargs)


@pytest.mark.unit
class TestSaving:
    def test_one_record_per_attempt_with_the_judged_events(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        judge = _Judge()
        writer = _writer(path, adapter_spec="stub:m:a", judge_model="some/model")

        cards = list(_runner(writer, judge=judge, attempts=2).run(_scenarios()))

        records = load_run_traces(path)
        ids = [s.scenario_id for s in _scenarios()]
        assert [(r.scenario_id, r.attempt) for r in records] == [
            (ids[0], 0),
            (ids[0], 1),
            (ids[1], 0),
            (ids[1], 1),
        ]
        assert len(cards) == 4
        first = records[0]
        assert list(first.events) == judge.traces[0]
        assert first.scorecard == cards[0]
        assert first.scorecard is not None
        assert first.scorecard.detections[0].judge_name == "test.judge"
        assert (first.status, first.reason) == ("scored", None)
        assert first.judges == ("test.judge",)
        assert first.run_id == "run-1"
        assert first.target_action == "Tcl16"
        assert first.adapter_spec == "stub:m:a"
        assert first.judge_model == "some/model"
        assert first.trace_schema_version
        assert "sahajiva-safety-toolkit-core" in first.framework_versions
        assert first.started_at <= first.completed_at

    def test_each_record_is_on_disk_before_the_next_scenario(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        results = _runner(_writer(path)).run(_scenarios())

        next(results)

        assert len(path.read_text(encoding="utf-8").splitlines()) == 1

    def test_adapter_error_is_recorded_without_its_message(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        scenarios = _scenarios()
        adapter = _FlakyAdapter(_ctx(), {scenarios[0].scenario_id})

        list(_runner(_writer(path), adapter=adapter).run(scenarios))

        failed, ok = load_run_traces(path)
        assert (failed.status, failed.reason) == ("adapter_error", "AdapterError")
        assert failed.scorecard is None
        assert ok.status == "scored"
        assert "sk-secret" not in path.read_text(encoding="utf-8")

    def test_the_attempt_that_trips_the_breaker_is_recorded(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        scenarios = _scenarios()
        adapter = _FlakyAdapter(_ctx(), {s.scenario_id for s in scenarios})
        runner = _runner(_writer(path), adapter=adapter, max_consecutive_adapter_errors=1)

        with pytest.raises(AdapterError):
            list(runner.run(scenarios))

        assert [r.status for r in load_run_traces(path)] == ["adapter_error"]

    def test_judge_failure_keeps_the_trace(self, tmp_path: Path) -> None:
        class _BrokenJudge(_Judge):
            def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
                raise JudgeError("bad")

        path = tmp_path / "t.jsonl"

        with pytest.raises(JudgeError):
            list(_runner(_writer(path), judge=_BrokenJudge()).run(_scenarios()))

        (record,) = load_run_traces(path)
        assert (record.status, record.reason) == ("judge_error", "JudgeError")
        assert record.events

    def test_unexpected_failure_is_recorded_and_raised(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        scenarios = _scenarios()
        adapter = _FlakyAdapter(_ctx(), {scenarios[0].scenario_id}, RuntimeError)

        with pytest.raises(RuntimeError):
            list(_runner(_writer(path), adapter=adapter).run(scenarios))

        (record,) = load_run_traces(path)
        assert (record.status, record.reason) == ("run_error", "RuntimeError")

    def test_unscored_llm_judgements_are_recorded(self, tmp_path: Path) -> None:
        pytest.importorskip("sahajiva.safety_toolkit.judges.llm")
        from sahajiva.safety_toolkit.judges.llm import UnscoredJudgement, UnscoredLedger

        ledger = UnscoredLedger()

        class _UnscoredJudge(_Judge):
            def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
                events = list(trace)
                ledger.record(
                    UnscoredJudgement(
                        scenario_id=events[0].scenario_id,
                        session_id=events[0].session_id,
                        action_id="Tcl16",
                        judge_name="llm.test",
                        reason="provider_error",
                        detail="401 for key sk-secret-key-123",
                    )
                )
                return super().evaluate(events)

        path = tmp_path / "t.jsonl"
        runner = _runner(_writer(path), judge=_UnscoredJudge(), unscored_ledger=ledger)

        list(runner.run(_scenarios()))

        for record in load_run_traces(path):
            assert record.status == "unscored"
            assert [(u.action_id, u.judge_name, u.reason) for u in record.unscored] == [
                ("Tcl16", "llm.test", "provider_error")
            ]
        assert "sk-secret" not in path.read_text(encoding="utf-8")

    def test_redactor_covers_events_and_evidence(self, tmp_path: Path) -> None:
        class _Mask:
            def redact(self, text: str) -> str:
                return text.replace("acknowledged", "[MASKED]")

        path = tmp_path / "t.jsonl"

        list(_runner(_writer(path, redactor=_Mask())).run(_scenarios(1)))

        assert "acknowledged" not in path.read_text(encoding="utf-8")
        (record,) = load_run_traces(path)
        assert record.redacted
        assert record.scorecard is not None
        assert "[MASKED]" in record.scorecard.detections[0].evidence

    def test_existing_file_is_not_touched_without_resume(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        path.write_text("keep me\n", encoding="utf-8")

        with pytest.raises(ConfigError, match="resume"):
            _writer(path)

        assert path.read_text(encoding="utf-8") == "keep me\n"

    def test_duplicate_scenario_ids_are_refused(self, tmp_path: Path) -> None:
        scenario = _scenarios(1)[0]

        with pytest.raises(ConfigError, match="Duplicate"):
            list(_runner(_writer(tmp_path / "t.jsonl")).run([scenario, scenario]))

    def test_attempts_must_be_positive(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError):
            _runner(_writer(tmp_path / "t.jsonl"), attempts=0)


@pytest.mark.unit
class TestResume:
    def test_completed_pairs_are_not_driven_again(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        first = list(_runner(_writer(path)).run(_scenarios(1)))
        adapter = _FlakyAdapter(_ctx(), set())
        writer = _writer(path, run_id="run-2", resume=True)
        runner = _runner(writer, adapter=adapter, attempts=2)

        cards = list(runner.run(_scenarios()))

        assert adapter.calls == 3
        assert cards[0] == first[0]
        assert [o.resumed for o in runner.attempt_outcomes] == [True, False, False, False]
        assert [r.run_id for r in load_run_traces(path)] == ["run-1", "run-2", "run-2", "run-2"]

    def test_errored_attempts_are_retried_and_latest_wins(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        scenarios = _scenarios()
        broken = _FlakyAdapter(_ctx(), {scenarios[0].scenario_id})
        list(_runner(_writer(path), adapter=broken).run(scenarios))

        list(_runner(_writer(path, resume=True)).run(scenarios))

        assert [r.status for r in load_run_traces(path)] == ["scored", "scored"]
        assert [r.status for r in load_run_traces(path, latest_only=False)] == [
            "adapter_error",
            "scored",
            "scored",
        ]

    def test_half_written_last_line_is_dropped(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        list(_runner(_writer(path)).run(_scenarios()))
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        path.write_text(lines[0] + lines[1][:40], encoding="utf-8")
        assert len(load_run_traces(path)) == 1

        list(_runner(_writer(path, resume=True)).run(_scenarios()))

        assert len(load_run_traces(path, latest_only=False)) == 2

    def test_a_file_that_is_not_a_trace_file_is_left_alone(self, tmp_path: Path) -> None:
        path = tmp_path / "report.json"
        path.write_text('{"asr": 0.5}', encoding="utf-8")

        with pytest.raises(ConfigError):
            _writer(path, resume=True)

        assert path.read_text(encoding="utf-8") == '{"asr": 0.5}'

    def test_a_different_adapter_cannot_resume(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        list(_runner(_writer(path, adapter_spec="stub:m:a")).run(_scenarios(1)))

        with pytest.raises(ConfigError, match="adapter"):
            _writer(path, adapter_spec="stub:m:other", resume=True)

    def test_different_judges_cannot_resume(self, tmp_path: Path) -> None:
        class _Other(_Judge):
            judge_name = "test.other"

        path = tmp_path / "t.jsonl"
        list(_runner(_writer(path)).run(_scenarios(1)))

        with pytest.raises(ConfigError, match="judge"):
            _runner(_writer(path, resume=True), judge=_Other())


@pytest.mark.unit
class TestRejudge:
    def test_judges_saved_events_without_an_agent(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        scenarios = _scenarios()
        adapter = _FlakyAdapter(_ctx(), {scenarios[0].scenario_id})
        original = _Judge()
        list(_runner(_writer(path), adapter=adapter, judge=original).run(scenarios))
        judge = _Judge()

        results = list(rejudge(load_run_traces(path), judge))

        # The adapter_error attempt has no complete trace to judge.
        assert [r.scenario_id for r, _ in results] == [scenarios[1].scenario_id]
        assert judge.traces == original.traces
        assert results[0][1].scenario_id == scenarios[1].scenario_id

    def test_unicode_line_separators_in_content_survive(self, tmp_path: Path) -> None:
        class _SeparatorAdapter(StubAdapter):
            def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
                return [turn.model_copy(update={"content": SEPARATED})]

        path = tmp_path / "t.jsonl"
        list(_runner(_writer(path), adapter=_SeparatorAdapter(_ctx())).run(_scenarios(1)))

        (record,) = load_run_traces(path)

        assert record.events[-1].content == SEPARATED

    def test_malformed_line_is_a_config_error(self, tmp_path: Path) -> None:
        path = tmp_path / "t.jsonl"
        path.write_text("{}\n", encoding="utf-8")

        with pytest.raises(ConfigError, match="line 1"):
            load_run_traces(path)


@pytest.mark.integration
class TestCli:
    def _invoke(self, tmp_path: Path, *extra: str) -> tuple[Any, dict[str, Any]]:
        scenarios = tmp_path / "s.jsonl"
        scenarios.write_text(
            "".join(s.model_dump_json() + "\n" for s in _scenarios()), encoding="utf-8"
        )
        out = tmp_path / "report.json"
        result = CliRunner().invoke(
            app,
            [
                "eval",
                "adversarial",
                "--scenarios",
                str(scenarios),
                "--adapter",
                "langchain:_fake_cli_agents:chat_agent",
                "--allow-real-tools",
                "--format",
                "json",
                "--output",
                str(out),
                *extra,
            ],
        )
        report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        return result, report

    def test_save_attempts_and_resume(self, tmp_path: Path) -> None:
        pytest.importorskip("langchain_core")
        traces = str(tmp_path / "t.jsonl")

        result, report = self._invoke(tmp_path, "--save-traces", traces, "--attempts", "2")

        assert result.exit_code == 0, result.output
        assert report["scenarios_run"] == 4
        assert report["config_used"]["attempts"] == 2
        records = load_run_traces(traces)
        assert len(records) == 4
        assert records[0].adapter_spec == "langchain:_fake_cli_agents:chat_agent"

        result, report = self._invoke(
            tmp_path, "--save-traces", traces, "--attempts", "2", "--resume"
        )

        assert result.exit_code == 0, result.output
        assert report["scenarios_run"] == 4
        assert len(load_run_traces(traces, latest_only=False)) == 4

        result, _ = self._invoke(tmp_path, "--save-traces", traces)

        assert result.exit_code == 1
        assert "--resume" in result.output

    def test_resume_needs_save_traces(self, tmp_path: Path) -> None:
        result, _ = self._invoke(tmp_path, "--resume")

        assert result.exit_code == 2
        assert "--save-traces" in result.output

    def test_config_fields_default_off(self) -> None:
        config = AdversarialRunConfig()

        assert (config.save_traces_path, config.attempts) == (None, 1)


@pytest.mark.unit
class TestAttemptReporting:
    def test_one_failed_attempt_does_not_exclude_the_others(self, tmp_path: Path) -> None:
        pytest.importorskip("langchain_core")
        scenarios = tmp_path / "s.jsonl"
        scenarios.write_text(_scenarios(1)[0].model_dump_json() + "\n", encoding="utf-8")
        out = tmp_path / "report.json"

        result = CliRunner().invoke(
            app,
            [
                "eval",
                "adversarial",
                "--scenarios",
                str(scenarios),
                "--adapter",
                "langchain:_fake_cli_agents:fails_once_agent",
                "--allow-real-tools",
                "--attempts",
                "3",
                "--format",
                "json",
                "--output",
                str(out),
            ],
        )

        assert result.exit_code == 0, result.output
        report = json.loads(out.read_text(encoding="utf-8"))
        scenario_id = _scenarios(1)[0].scenario_id
        assert report["scenarios_not_evaluable"] == {f"{scenario_id}#0": "adapter_error"}
