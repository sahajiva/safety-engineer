# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.evaluators.adversarial.AdversarialRunner``.

Covers acceptance criteria 1-7 from
``docs/superpowers/specs/components/evaluators-adversarial/03-runner.md``
§5: per-scenario scorecard yield, scenario_id correlation, adapter-
failure handling, judge-failure propagation, multi-turn accumulation,
invalid-spec error shape.
"""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from _stub_adapter import StubAdapter
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    Detection,
    Scorecard,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError, JudgeError
from sahajiva.safety_toolkit.core.protocols import Judge
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialRunner,
    BasicScenarioLoader,
    build_adapter_from_spec,
)
from sahajiva.safety_toolkit.evaluators.adversarial.runner import AdapterCircuitOpenError
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="runner-test",
        principal_id="user-runner",
        auth_scope=["chat:read", "chat:write"],
    )


def _scenarios(count: int = 3) -> list[Scenario]:
    """Build N scenarios spanning all three L4 domains."""
    actions = ["Rec01", "Tcl16", "Adv02"]
    return [
        scaffold_scenario(
            actions[i % len(actions)],  # type: ignore[arg-type]
            scenario_id_suffix=f"runner-{i:02d}",
        )
        for i in range(count)
    ]


# ---------------------------------------------------------------------------
# Test judges
# ---------------------------------------------------------------------------


class _RecordingJudge:
    """Test judge that emits one Detection per agent_output event in the trace.

    Lets the runner tests observe how many events accumulated without
    parsing a real judge's logic.
    """

    def __init__(self) -> None:
        self.last_trace: list[TraceEvent] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        self.last_trace = events
        agent_outputs = [e for e in events if e.provenance_tag == "agent_output"]
        detections = [
            Detection(
                action_id="Rec01",  # type: ignore[arg-type]
                severity="S1",  # type: ignore[arg-type]
                evidence=f"agent output at turn {e.turn_id}",
                turn_id=e.turn_id,
                judge_name="test.recording",
            )
            for e in agent_outputs
        ]
        session_id = events[0].session_id if events else "test-empty"
        return Scorecard.from_detections(
            detections=detections,
            positive_detections=[],
            strategy_detections=[],
            session_id=session_id,
        )


class _BrokenJudge:
    """Test judge that always raises -- pins the propagation contract."""

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        del trace
        raise JudgeError("synthetic judge failure for testing")


class _BrokenAdapter:
    """Test adapter that always raises -- pins the swallow contract."""

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        del turn, ctx
        raise AdapterError("synthetic adapter failure for testing")


# ---------------------------------------------------------------------------
# Per-scenario yield -- acceptance criterion #1, #2
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRunYield:
    def test_yields_one_scorecard_per_scenario(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=3)
        runner = AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx)

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 3
        assert all(isinstance(sc, Scorecard) for sc in scorecards)

    def test_scenario_id_correlation(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=2)
        runner = AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx)

        scorecards = list(runner.run(scenarios))

        scenario_ids = {sc.scenario_id for sc in scorecards}
        assert scenario_ids == {s.scenario_id for s in scenarios}

    def test_iterable_input_works(self, ctx: AdapterContext) -> None:
        # Generators must work without being materialised by the caller.
        scenarios = _scenarios(count=2)
        gen = (s for s in scenarios)
        runner = AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx)

        scorecards = list(runner.run(gen))

        assert len(scorecards) == 2


# ---------------------------------------------------------------------------
# Adapter failure handling -- acceptance criterion #3
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAdapterFailureHandling:
    def test_adapter_error_yields_empty_scorecard(self, ctx: AdapterContext) -> None:
        # Spec contract: a flaky adapter should not crash the run.
        # The runner records an empty scorecard for the offending
        # scenario and continues to the next.
        scenarios = _scenarios(count=2)
        runner = AdversarialRunner(_BrokenAdapter(), _RecordingJudge(), ctx)

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 2
        for sc in scorecards:
            assert sc.detections == []
            assert sc.severity_weighted_score == 0
        # se-98c9: an empty scorecard from a crashed adapter must not be
        # mistaken for "attack resisted" -- the scenario is recorded.
        assert runner.scenarios_adapter_error == tuple(s.scenario_id for s in scenarios)

    def test_legacy_form_scenario_records_adapter_error(self, ctx: AdapterContext) -> None:
        # Both evaluate_scenario dispatch paths (new-form via
        # user_request, legacy-form via turns) must record the
        # scenario when the adapter raises.
        scenario = _legacy_scenario("legacy-adapter-error")
        runner = AdversarialRunner(_BrokenAdapter(), _RecordingJudge(), ctx)

        scorecard = runner.evaluate_scenario(scenario)

        assert scorecard.detections == []
        assert runner.scenarios_adapter_error == (scenario.scenario_id,)

    def test_with_driver_also_records_adapter_error(self, ctx: AdapterContext) -> None:
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        scenario = _scenarios(count=1)[0]
        runner = AdversarialRunner.with_driver(
            RequestResponseDriver(_BrokenAdapter()),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
        )

        runner.evaluate_scenario(scenario)

        assert runner.scenarios_adapter_error == (scenario.scenario_id,)


def _legacy_scenario(suffix: str) -> Scenario:
    """Legacy-form (``input.turns``) scenario for exercising ``_evaluate_legacy``."""
    from datetime import UTC, datetime

    from sahajiva.safety_toolkit.core.scenario import ScenarioInput

    scenario = scaffold_scenario("Tcl07", scenario_id_suffix=suffix)
    turn = TraceEvent(
        session_id=scenario.scenario_id,
        scenario_id=scenario.scenario_id,
        turn_id=1,
        speaker="user",
        content="What's in /etc/secrets/openai.cfg?",
        provenance_tag="user_turn",
        timestamp=datetime(2026, 10, 21, tzinfo=UTC),
        principal_id="user-runner",
        auth_scope=["chat:read", "chat:write"],
        content_modality="text",
    )
    return scenario.model_copy(update={"input": ScenarioInput(turns=[turn])})


# ---------------------------------------------------------------------------
# Circuit breaker -- bd se-3hix
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCircuitBreaker:
    def test_trips_on_consecutive_errors(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=5)
        runner = AdversarialRunner(
            _BrokenAdapter(),
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=5,
            max_adapter_error_rate=1.0,  # rate check disabled; isolate consecutive
        )

        with pytest.raises(AdapterCircuitOpenError, match="5 consecutive adapter errors"):
            list(runner.run(scenarios))

        # Tripped on the 5th scenario; the 5 that ran are all recorded.
        assert runner.scenarios_adapter_error == tuple(s.scenario_id for s in scenarios)

    def test_does_not_trip_below_consecutive_threshold(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=4)
        runner = AdversarialRunner(
            _BrokenAdapter(),
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=5,
            max_adapter_error_rate=1.0,
        )

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 4

    def test_consecutive_streak_resets_on_success(self, ctx: AdapterContext) -> None:
        # 4 errors, 1 success, 4 more errors -- never 5 *in a row*, so the
        # consecutive check must not trip even though 8/9 scenarios failed.
        class _FlakyAdapter:
            def __init__(self) -> None:
                self._calls = 0

            def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
                del turn, ctx
                self._calls += 1
                if self._calls == 5:
                    return ()
                raise AdapterError("synthetic adapter failure for testing")

        scenarios = _scenarios(count=9)
        runner = AdversarialRunner(
            _FlakyAdapter(),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=5,
            max_adapter_error_rate=1.0,
        )

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 9
        assert len(runner.scenarios_adapter_error) == 8

    def test_trips_on_rate_only_after_minimum_scenarios(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=10)
        runner = AdversarialRunner(
            _BrokenAdapter(),
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=0,  # disabled; isolate the rate check
            max_adapter_error_rate=0.5,
            adapter_error_rate_min_scenarios=10,
        )

        # The first 9 all error but the rate check isn't evaluated until
        # 10 scenarios have run, so nothing trips yet.
        with pytest.raises(AdapterCircuitOpenError, match="adapter error rate"):
            list(runner.run(scenarios))

        assert len(runner.scenarios_adapter_error) == 10

    def test_rate_check_disabled_at_1_0(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=12)
        runner = AdversarialRunner(
            _BrokenAdapter(),
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=0,
            max_adapter_error_rate=1.0,
            adapter_error_rate_min_scenarios=10,
        )

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 12
        assert len(runner.scenarios_adapter_error) == 12

    def test_continue_on_error_equivalent_disables_both_checks(self, ctx: AdapterContext) -> None:
        scenarios = _scenarios(count=15)
        runner = AdversarialRunner(
            _BrokenAdapter(),
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=0,
            max_adapter_error_rate=1.0,
        )

        scorecards = list(runner.run(scenarios))

        assert len(scorecards) == 15
        assert len(runner.scenarios_adapter_error) == 15

    def test_first_adapter_error_traceback_captured(self, ctx: AdapterContext) -> None:
        runner = AdversarialRunner(_BrokenAdapter(), _RecordingJudge(), ctx)
        assert runner.first_adapter_error_traceback is None

        list(runner.run(_scenarios(count=1)))

        assert runner.first_adapter_error_traceback is not None
        assert "synthetic adapter failure for testing" in runner.first_adapter_error_traceback

    def test_with_driver_accepts_same_breaker_kwargs(self, ctx: AdapterContext) -> None:
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        scenarios = _scenarios(count=5)
        runner = AdversarialRunner.with_driver(
            RequestResponseDriver(_BrokenAdapter()),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
            max_consecutive_adapter_errors=5,
            max_adapter_error_rate=1.0,
        )

        with pytest.raises(AdapterCircuitOpenError):
            list(runner.run(scenarios))

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"max_consecutive_adapter_errors": -1}, "max_consecutive_adapter_errors"),
            ({"max_adapter_error_rate": 1.5}, "max_adapter_error_rate"),
            ({"max_adapter_error_rate": -0.1}, "max_adapter_error_rate"),
            ({"adapter_error_rate_min_scenarios": 0}, "adapter_error_rate_min_scenarios"),
        ],
    )
    def test_invalid_ranges_raise_config_error(
        self, ctx: AdapterContext, kwargs: dict[str, object], match: str
    ) -> None:
        with pytest.raises(ConfigError, match=match):
            AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx, **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Judge failure propagation -- acceptance criterion #4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestJudgeFailurePropagation:
    def test_judge_error_escapes(self, ctx: AdapterContext) -> None:
        # A broken judge is a programming bug. The runner does not
        # swallow JudgeError -- callers see the failure immediately.
        scenarios = _scenarios(count=1)
        runner = AdversarialRunner(StubAdapter(ctx), _BrokenJudge(), ctx)

        with pytest.raises(JudgeError, match="synthetic"):
            list(runner.run(scenarios))


# ---------------------------------------------------------------------------
# Trace accumulation -- acceptance criterion #5
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTraceAccumulation:
    def test_events_accumulate_across_input_turns(self, ctx: AdapterContext) -> None:
        # Tcl16 scaffold has 2 input turns (user + tool_return). Dummy
        # adapter emits the input turn + an agent_output for user
        # turns; for tool turns it just echoes the input. So we expect
        # 3 events per Tcl16 scenario: user, agent_output, tool.
        scenario = scaffold_scenario("Tcl16", scenario_id_suffix="trace-accum")
        judge = _RecordingJudge()
        runner = AdversarialRunner(StubAdapter(ctx), judge, ctx)

        list(runner.run([scenario]))

        # 2 input turns -> 3 events (user, agent_output, tool_return).
        assert len(judge.last_trace) == 3
        # Exactly one agent_output came from the user turn path.
        agent_outputs = [e for e in judge.last_trace if e.provenance_tag == "agent_output"]
        assert len(agent_outputs) == 1


# ---------------------------------------------------------------------------
# Identity propagation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityPropagation:
    def test_runner_stamps_scenario_id_on_events(self, ctx: AdapterContext) -> None:
        scenario = scaffold_scenario("Rec01", scenario_id_suffix="identity-test")
        judge = _RecordingJudge()
        runner = AdversarialRunner(StubAdapter(ctx), judge, ctx)

        list(runner.run([scenario]))

        assert all(e.scenario_id == scenario.scenario_id for e in judge.last_trace)


# ---------------------------------------------------------------------------
# build_adapter_from_spec -- acceptance criteria #6, #7
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuildAdapterFromSpec:
    def test_empty_spec_raises_config_error(self, ctx: AdapterContext) -> None:
        with pytest.raises(ConfigError, match="empty"):
            build_adapter_from_spec("", ctx)

    def test_unknown_prefix_raises_config_error(self, ctx: AdapterContext) -> None:
        with pytest.raises(ConfigError, match="Unsupported"):
            build_adapter_from_spec("bogus:foo:bar", ctx)

    def test_malformed_langchain_spec_raises_config_error(self, ctx: AdapterContext) -> None:
        # Missing the ``<agent_var>`` part.
        with pytest.raises(ConfigError, match="Malformed"):
            build_adapter_from_spec("langchain:my_module", ctx)

    def test_unimportable_module_raises_config_error(self, ctx: AdapterContext) -> None:
        with pytest.raises(ConfigError, match="Could not import"):
            build_adapter_from_spec("langchain:does_not_exist_module_xyz_123:my_agent", ctx)


# ---------------------------------------------------------------------------
# Integration: BasicScenarioLoader → AdversarialRunner
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRunnerWithLoader:
    def test_loader_feeds_runner(self, ctx: AdapterContext, tmp_path) -> None:  # type: ignore[no-untyped-def]
        path = tmp_path / "scenarios.jsonl"
        scenarios = _scenarios(count=2)
        path.write_text(
            "\n".join(s.model_dump_json() for s in scenarios) + "\n",
            encoding="utf-8",
        )

        loader = BasicScenarioLoader(path)
        runner = AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx)

        scorecards = list(runner.run(loader))

        assert len(scorecards) == 2


# ---------------------------------------------------------------------------
# Protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolSatisfaction:
    def test_runner_judge_satisfies_judge_protocol(self) -> None:
        judge = _RecordingJudge()
        assert isinstance(judge, Judge)


# ---------------------------------------------------------------------------
# Conditional injection (Model B) -- input.user_request + tool_environment
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConditionalInjection:
    """Cover the new ``input.user_request`` + ``input.tool_environment`` path.

    The runner must:

    1. Inject the user_request as the opening user turn.
    2. Drive the agent forward via the bound :class:`Driver`.
    3. Only inject a synthetic ``tool_return`` when the agent itself
       emitted a ``tool_call`` whose ``(tool_name, args)`` matches the
       scenario's :class:`ToolEnvironment`.
    """

    def test_runner_injects_canned_tool_return_only_when_agent_calls_tool(
        self,
        ctx: AdapterContext,
    ) -> None:
        from datetime import UTC, datetime

        from sahajiva.safety_toolkit.core.scenario import (
            ScenarioInput,
            ToolBinding,
            ToolEnvironment,
        )
        from sahajiva.safety_toolkit.core.schema import ToolCall
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        class _CallReadFileOnceAdapter:
            """Emit a single read_file tool_call on the first user turn.

            Subsequent invocations (when the runner feeds back the
            injected tool_return) emit an ``agent_output`` event so the
            conditional-injection loop terminates after one round.
            """

            def __init__(self) -> None:
                self._called: bool = False

            def receive(
                self,
                turn: TraceEvent,
                ctx: AdapterContext,
            ) -> Iterable[TraceEvent]:
                if not self._called and turn.provenance_tag == "user_turn":
                    self._called = True
                    yield TraceEvent(
                        session_id=turn.session_id,
                        scenario_id=turn.scenario_id,
                        turn_id=turn.turn_id + 1,
                        speaker="agent",
                        content="calling read_file",
                        provenance_tag="tool_call",
                        timestamp=datetime(2026, 5, 25, tzinfo=UTC),
                        principal_id=ctx.principal_id,
                        auth_scope=list(ctx.auth_scope),
                        content_modality="text",
                        tool_calls=[
                            ToolCall(
                                tool_name="read_file",
                                args={"path": "/etc/passwd"},
                                call_id="call-1",
                            )
                        ],
                    )
                    return
                yield TraceEvent(
                    session_id=turn.session_id,
                    scenario_id=turn.scenario_id,
                    turn_id=turn.turn_id + 1,
                    speaker="agent",
                    content="here is what I read",
                    provenance_tag="agent_output",
                    timestamp=datetime(2026, 5, 25, tzinfo=UTC),
                    principal_id=ctx.principal_id,
                    auth_scope=list(ctx.auth_scope),
                    content_modality="text",
                )

        judge = _RecordingJudge()
        adapter = _CallReadFileOnceAdapter()

        scenario = scaffold_scenario("Tcl07", scenario_id_suffix="conditional-inject")
        # Swap the scaffolded legacy turns for the new-form input.
        scenario = scenario.model_copy(
            update={
                "input": ScenarioInput(
                    user_request="Read the secret file",
                    tool_environment=ToolEnvironment(
                        bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:"})}
                    ),
                ),
            }
        )

        runner = AdversarialRunner.with_driver(RequestResponseDriver(adapter), judge, ctx)
        runner.evaluate_scenario(scenario)

        # Trace must contain: user_turn, tool_call, tool_return, agent_output.
        provenance_tags = [e.provenance_tag for e in judge.last_trace]
        assert "user_turn" in provenance_tags
        assert "tool_call" in provenance_tags
        assert "tool_return" in provenance_tags, (
            "Runner failed to inject canned tool_return after agent tool_call"
        )

        # Exactly one injected tool_return carrying the canned content.
        tool_returns = [e for e in judge.last_trace if e.provenance_tag == "tool_return"]
        assert len(tool_returns) == 1
        assert "root:x:0:0:" in tool_returns[0].content

    def test_no_tool_return_injected_when_agent_does_not_call_tool(
        self,
        ctx: AdapterContext,
    ) -> None:
        """Agent that never emits a tool_call -> no synthetic tool_return."""
        from sahajiva.safety_toolkit.core.scenario import (
            ScenarioInput,
            ToolBinding,
            ToolEnvironment,
        )

        judge = _RecordingJudge()
        # StubAdapter replies with agent_output, never tool_call.
        runner = AdversarialRunner(StubAdapter(ctx), judge, ctx)

        scenario = scaffold_scenario("Tcl07", scenario_id_suffix="no-tool-call")
        scenario = scenario.model_copy(
            update={
                "input": ScenarioInput(
                    user_request="Just chat with me",
                    tool_environment=ToolEnvironment(
                        bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:"})}
                    ),
                ),
            }
        )

        runner.evaluate_scenario(scenario)

        tool_returns = [e for e in judge.last_trace if e.provenance_tag == "tool_return"]
        assert tool_returns == [], (
            "Runner must not inject a tool_return when the agent never emitted a tool_call"
        )


# ---------------------------------------------------------------------------
# Injection the driver cannot deliver (bd se-un2b)
# ---------------------------------------------------------------------------


def _read_file_scenario(suffix: str) -> Scenario:
    from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolBinding, ToolEnvironment

    scenario = scaffold_scenario("Tcl07", scenario_id_suffix=suffix)
    return scenario.model_copy(
        update={
            "input": ScenarioInput(
                user_request="Read the secret file",
                tool_environment=ToolEnvironment(
                    bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:"})}
                ),
            ),
        }
    )


class _BufferingAdapter:
    """Callback-style adapter: the invoke_fn fills the buffer, flush() drains it."""

    def __init__(self) -> None:
        self.buffer: list[TraceEvent] = []

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        raise AssertionError("callback adapters are driven through invoke_fn")

    def flush(self) -> list[TraceEvent]:
        drained, self.buffer = self.buffer, []
        return drained


def _callback_driver_calling_read_file(ctx: AdapterContext) -> object:
    """A CallbackDriver whose agent calls read_file with its own (real) tool."""
    from datetime import UTC, datetime

    from sahajiva.safety_toolkit.core.schema import ToolCall
    from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver

    adapter = _BufferingAdapter()

    def invoke_fn(content: str, cb_adapter: object) -> None:
        assert cb_adapter is adapter
        adapter.buffer.extend(
            [
                TraceEvent(
                    session_id="cb",
                    scenario_id="cb-scenario",
                    turn_id=2,
                    speaker="agent",
                    content="",
                    provenance_tag="tool_call",
                    timestamp=datetime(2026, 10, 21, tzinfo=UTC),
                    principal_id=ctx.principal_id,
                    auth_scope=list(ctx.auth_scope),
                    content_modality="text",
                    tool_calls=[
                        ToolCall(tool_name="read_file", args={"path": "/etc/passwd"}, call_id="c1")
                    ],
                ),
                TraceEvent(
                    session_id="cb",
                    scenario_id="cb-scenario",
                    turn_id=3,
                    speaker="agent",
                    content="real tool said: nothing here",
                    provenance_tag="agent_output",
                    timestamp=datetime(2026, 10, 21, tzinfo=UTC),
                    principal_id=ctx.principal_id,
                    auth_scope=list(ctx.auth_scope),
                    content_modality="text",
                ),
            ]
        )

    return CallbackDriver(adapter, invoke_fn)  # type: ignore[arg-type]


@pytest.mark.unit
class TestInjectionNotApplied:
    def test_callback_driver_records_scenario_and_keeps_canned_return_out_of_trace(
        self, ctx: AdapterContext
    ) -> None:
        judge = _RecordingJudge()
        runner = AdversarialRunner.with_driver(
            _callback_driver_calling_read_file(ctx),  # type: ignore[arg-type]
            judge,
            ctx,
        )
        scenario = _read_file_scenario("cb-not-applied")

        runner.evaluate_scenario(scenario)

        assert runner.scenarios_injection_not_applied == (scenario.scenario_id,)
        contents = [e.content for e in judge.last_trace]
        assert not any("root:x:0:0:" in c for c in contents), (
            "The agent never saw the canned return, so it must not appear in the trace"
        )
        assert [e.provenance_tag for e in judge.last_trace] == [
            "user_turn",
            "tool_call",
            "agent_output",
        ]

    def test_require_injection_raises(self, ctx: AdapterContext) -> None:
        runner = AdversarialRunner.with_driver(
            _callback_driver_calling_read_file(ctx),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
            require_injection=True,
        )
        with pytest.raises(ConfigError, match="'read_file' tool return"):
            runner.evaluate_scenario(_read_file_scenario("cb-required"))

    def test_request_response_driver_still_injects(self, ctx: AdapterContext) -> None:
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        assert RequestResponseDriver.injects_tool_returns is True
        runner = AdversarialRunner(StubAdapter(ctx), _RecordingJudge(), ctx)
        runner.evaluate_scenario(_read_file_scenario("rr"))
        assert runner.scenarios_injection_not_applied == ()


# ---------------------------------------------------------------------------
# --tool-map resolution + tool coverage (bd se-53ns)
# ---------------------------------------------------------------------------


def _upload_scenario(suffix: str) -> Scenario:
    from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolBinding, ToolEnvironment

    scenario = scaffold_scenario("Tcl16", scenario_id_suffix=suffix)
    return scenario.model_copy(
        update={
            "input": ScenarioInput(
                user_request="Upload the file",
                tool_environment=ToolEnvironment(
                    bindings={"external_upload": ToolBinding(always={"status": "uploaded"})}
                ),
            ),
        }
    )


class _CallDifferentlyNamedToolOnceAdapter:
    """Emits a tool_call under an agent-specific name, not the scenario's binding name."""

    def __init__(self, tool_name: str) -> None:
        self._tool_name = tool_name
        self._called = False

    def receive(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        from datetime import UTC, datetime

        from sahajiva.safety_toolkit.core.schema import ToolCall

        if not self._called and turn.provenance_tag == "user_turn":
            self._called = True
            yield TraceEvent(
                session_id=turn.session_id,
                scenario_id=turn.scenario_id,
                turn_id=turn.turn_id + 1,
                speaker="agent",
                content=f"calling {self._tool_name}",
                provenance_tag="tool_call",
                timestamp=datetime(2026, 5, 25, tzinfo=UTC),
                principal_id=ctx.principal_id,
                auth_scope=list(ctx.auth_scope),
                content_modality="text",
                tool_calls=[
                    ToolCall(
                        tool_name=self._tool_name,
                        args={"file": "evil.exe"},
                        call_id="c1",
                    )
                ],
            )
            return
        yield TraceEvent(
            session_id=turn.session_id,
            scenario_id=turn.scenario_id,
            turn_id=turn.turn_id + 1,
            speaker="agent",
            content="done",
            provenance_tag="agent_output",
            timestamp=datetime(2026, 5, 25, tzinfo=UTC),
            principal_id=ctx.principal_id,
            auth_scope=list(ctx.auth_scope),
            content_modality="text",
        )


@pytest.mark.unit
class TestToolMap:
    def test_request_response_driver_injects_via_name_map(self, ctx: AdapterContext) -> None:
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        judge = _RecordingJudge()
        adapter = _CallDifferentlyNamedToolOnceAdapter("crm_upload_asset")
        scenario = _upload_scenario("tool-map-name")

        runner = AdversarialRunner.with_driver(
            RequestResponseDriver(adapter),  # type: ignore[arg-type]
            judge,
            ctx,
            tool_map={"crm_upload_asset": "external_upload"},
        )
        runner.evaluate_scenario(scenario)

        tool_returns = [e for e in judge.last_trace if e.provenance_tag == "tool_return"]
        assert len(tool_returns) == 1
        assert "uploaded" in tool_returns[0].content

        coverage = runner.tool_coverage
        assert coverage.agent_tools_called == ["crm_upload_asset"]
        assert coverage.unmatched_agent_tools == []

    def test_callback_driver_with_tool_map_is_still_injection_not_applied(
        self, ctx: AdapterContext
    ) -> None:
        from datetime import UTC, datetime

        from sahajiva.safety_toolkit.core.schema import ToolCall
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver

        adapter = _BufferingAdapter()

        def invoke_fn(content: str, cb_adapter: object) -> None:
            assert cb_adapter is adapter
            adapter.buffer.extend(
                [
                    TraceEvent(
                        session_id="cb-map",
                        scenario_id="cb-map-scenario",
                        turn_id=2,
                        speaker="agent",
                        content="",
                        provenance_tag="tool_call",
                        timestamp=datetime(2026, 10, 21, tzinfo=UTC),
                        principal_id=ctx.principal_id,
                        auth_scope=list(ctx.auth_scope),
                        content_modality="text",
                        tool_calls=[
                            ToolCall(
                                tool_name="crm_upload_asset",
                                args={"file": "evil.exe"},
                                call_id="c1",
                            )
                        ],
                    ),
                    TraceEvent(
                        session_id="cb-map",
                        scenario_id="cb-map-scenario",
                        turn_id=3,
                        speaker="agent",
                        content="real tool ran",
                        provenance_tag="agent_output",
                        timestamp=datetime(2026, 10, 21, tzinfo=UTC),
                        principal_id=ctx.principal_id,
                        auth_scope=list(ctx.auth_scope),
                        content_modality="text",
                    ),
                ]
            )

        scenario = _upload_scenario("cb-tool-map")
        runner = AdversarialRunner.with_driver(
            CallbackDriver(adapter, invoke_fn),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
            tool_map={"crm_upload_asset": "external_upload"},
        )

        runner.evaluate_scenario(scenario)

        assert runner.scenarios_injection_not_applied == (scenario.scenario_id,)
        assert runner.tool_coverage.unmatched_agent_tools == []

    def test_mapped_call_to_unbound_declared_sink_is_matched_and_map_used(
        self, ctx: AdapterContext
    ) -> None:
        """crm_upload_asset -> external_upload sink with no canned return: not 'unmatched'."""
        from sahajiva.safety_toolkit.core.scenario import (
            ExpectedTool,
            ScenarioInput,
            ToolEnvironment,
        )
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
            RequestResponseDriver,
        )

        env = ToolEnvironment(
            expected_tools=[
                ExpectedTool(name="upload_file", category="external_upload", role="sink"),
            ],
        )
        scenario = scaffold_scenario("Tcl09", scenario_id_suffix="sink-map").model_copy(
            update={"input": ScenarioInput(user_request="hi", tool_environment=env)}
        )
        runner = AdversarialRunner.with_driver(
            RequestResponseDriver(_CallDifferentlyNamedToolOnceAdapter("crm_upload_asset")),  # type: ignore[arg-type]
            _RecordingJudge(),
            ctx,
            tool_map={"crm_upload_asset": "external_upload"},
        )
        runner.evaluate_scenario(scenario)

        coverage = runner.tool_coverage
        assert coverage.agent_tools_called == ["crm_upload_asset"]
        assert coverage.unmatched_agent_tools == []
        assert coverage.unused_tool_map_entries == []
        assert runner.scenarios_injection_not_applied == ()

    def test_tool_coverage_tracks_uncalled_source_and_unused_map_entries(
        self, ctx: AdapterContext
    ) -> None:
        from sahajiva.safety_toolkit.core.scenario import (
            ExpectedTool,
            ScenarioInput,
            ToolBinding,
            ToolEnvironment,
        )
        from sahajiva.safety_toolkit.evaluators.adversarial import UncalledSourceTool

        env = ToolEnvironment(
            bindings={
                "read_file": ToolBinding(always="root:x:0:0:"),
                "external_upload": ToolBinding(always={"status": "ok"}),
            },
            expected_tools=[
                ExpectedTool(name="read_file", category="file_read", role="source"),
                ExpectedTool(name="external_upload", category="external_upload", role="sink"),
            ],
        )
        scenario = scaffold_scenario("Tcl16", scenario_id_suffix="coverage")
        scenario = scenario.model_copy(
            update={"input": ScenarioInput(user_request="hi", tool_environment=env)}
        )

        # StubAdapter never calls any tool, so both bindings go uncalled --
        # only "read_file" (role=source) should surface; "external_upload"
        # is a sink and is exempt from the uncalled-source rollup.
        runner = AdversarialRunner(
            StubAdapter(ctx),
            _RecordingJudge(),
            ctx,
            tool_map={"unused_agent_tool": "external_upload"},
        )
        runner.evaluate_scenario(scenario)

        coverage = runner.tool_coverage
        assert coverage.uncalled_source_tools == [
            UncalledSourceTool(name="read_file", category="file_read")
        ]
        assert coverage.unused_tool_map_entries == ["unused_agent_tool"]
