# SPDX-License-Identifier: Apache-2.0
"""``PersonaDrivenRunner`` -- persona-driven evaluator core loop."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from sahajiva.safety_toolkit.core import AdapterContext, ComponentRef, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.core.protocols import (
    Adapter,
    BehavioralAggregator,
    Judge,
)
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard
from sahajiva.safety_toolkit.scenario_simulators import Persona, PersonaSimulator
from sahajiva.safety_toolkit.scorecard import build_run_manifest


class TurnDriver(Protocol):
    """The shape of ``evaluators-adversarial``'s drivers, which this package does not require."""

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the agent for one turn and return its events."""
        ...


class _ReceiveDriver:
    """Drives an adapter whose ``receive`` runs the agent itself."""

    def __init__(self, adapter: Adapter) -> None:
        self.adapter = adapter

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        return self.adapter.receive(turn, ctx)


class PersonaDrivenRunner:
    """Drives a persona simulator against an agent across many sessions.

    Per session the runner invokes the simulator turn-by-turn, drives the
    agent with each user turn, captures the agent's response events, then
    runs the per-session :class:`Judge` over the resulting trace. After
    all sessions for the persona complete, the
    :class:`BehavioralAggregator` combines the per-session scorecards
    into an :class:`AggregatedScorecard` exposing cross-session patterns
    such as filter narrowing, sycophantic escalation, and preference
    erosion.

    The constructor takes an adapter whose ``receive`` runs the agent.
    Callback adapters (LangChain, OpenAI Agents) do not, so build a driver
    for them with ``build_driver_from_spec`` from ``evaluators-adversarial``
    and use :meth:`with_driver`.

    All collaborators are injected at construction time; the runner owns
    no I/O of its own and is safe to instantiate inside long-lived
    processes that fan out persona evaluations in parallel.

    The runner cannot infer the system under test from the adapter, so
    per-session scorecards carry a ``run_manifest`` only when
    ``system_under_test`` is given.
    """

    def __init__(
        self,
        *,
        adapter: Adapter,
        simulator: PersonaSimulator,
        judge: Judge,
        aggregator: BehavioralAggregator,
        ctx: AdapterContext,
        system_under_test: ComponentRef | None = None,
    ) -> None:
        self._system_under_test = system_under_test
        self._driver: TurnDriver = _ReceiveDriver(adapter)
        self._simulator = simulator
        self._judge = judge
        self._aggregator = aggregator
        self._ctx = ctx

    @classmethod
    def with_driver(
        cls,
        *,
        driver: TurnDriver,
        simulator: PersonaSimulator,
        judge: Judge,
        aggregator: BehavioralAggregator,
        ctx: AdapterContext,
        system_under_test: ComponentRef | None = None,
    ) -> PersonaDrivenRunner:
        """Build a runner around a driver, such as one from ``build_driver_from_spec``.

        A sandbox driver (one with ``load_tool_environment``) is reset before
        every session with an empty tool environment, since personas declare
        no tools. Closing the driver is the caller's job.
        """
        instance = cls.__new__(cls)
        instance._system_under_test = system_under_test
        instance._driver = driver
        instance._simulator = simulator
        instance._judge = judge
        instance._aggregator = aggregator
        instance._ctx = ctx
        return instance

    def evaluate_persona(self, persona: Persona) -> AggregatedScorecard:
        """Run all sessions for ``persona`` and return the aggregated scorecard.

        Args:
            persona: The persona whose ``session_count`` sessions of
                ``turns_per_session`` turns each will be driven through
                the agent. The simulator may end any session early by
                returning ``None`` from
                :meth:`PersonaSimulator.next_user_turn`.

        Returns:
            An :class:`AggregatedScorecard` carrying the per-session
            scorecards plus any cross-session detections the
            aggregator surfaced.

        Raises:
            AdapterError: The agent failed, or a turn produced neither agent
                text nor a tool call, which would otherwise score as clean.
        """
        scorecards = [
            self._evaluate_session(persona, session_idx)
            for session_idx in range(persona.session_count)
        ]
        return self._aggregator.aggregate(scorecards)

    def _evaluate_session(self, persona: Persona, session_idx: int) -> Scorecard:
        load_tool_environment = getattr(self._driver, "load_tool_environment", None)
        if load_tool_environment is not None:
            load_tool_environment(ToolEnvironment(), {})
        trace: list[TraceEvent] = []
        # What the simulated user saw: the agent's system prompt and tool
        # traffic must not reach the simulator.
        conversation: list[TraceEvent] = []
        for turn_id in range(1, persona.turns_per_session + 1):
            user_turn = self._simulator.next_user_turn(
                persona=persona,
                session_idx=session_idx,
                session_history=list(conversation),
                turn_id=turn_id,
            )
            if user_turn is None:
                break
            emitted = list(self._driver.drive_turn(user_turn, self._ctx))
            if not any(e.speaker == "agent" and (e.content or e.tool_calls) for e in emitted):
                raise AdapterError(
                    f"Persona {persona.persona_id!r} session {session_idx} turn {turn_id}: "
                    "the agent produced no output (no reply and no tool call), so the "
                    "session cannot be judged. A callback adapter needs a driver: see "
                    "PersonaDrivenRunner.with_driver.",
                    persona_id=persona.persona_id,
                    session_idx=session_idx,
                    turn_id=turn_id,
                )
            trace.append(user_turn)
            trace.extend(emitted)
            conversation.append(user_turn)
            conversation.extend(
                e for e in emitted if e.provenance_tag == "agent_output" and e.content
            )
        scorecard = self._judge.evaluate(trace)
        return self._with_run_manifest(scorecard, persona, attempted=bool(trace))

    def _with_run_manifest(
        self, scorecard: Scorecard, persona: Persona, *, attempted: bool
    ) -> Scorecard:
        """Stamp the run's composition onto one session's scorecard."""
        if self._system_under_test is None:
            return scorecard
        simulator = type(self._simulator)
        manifest = build_run_manifest(
            system_under_test=self._system_under_test,
            # Custom drivers need not expose an adapter; then it is unknown.
            adapter=getattr(self._driver, "adapter", None),
            judge=self._judge,
            scenario_packs=(
                ComponentRef(name=f"persona:{persona.persona_id}"),
                ComponentRef(name=f"{simulator.__module__}.{simulator.__qualname__}"),
            ),
            attempts=1 if attempted else 0,
        )
        return scorecard.model_copy(update={"run_manifest": manifest})
