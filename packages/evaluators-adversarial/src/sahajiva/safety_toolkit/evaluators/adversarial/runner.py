# SPDX-License-Identifier: Apache-2.0

"""``AdversarialRunner`` -- the core evaluator loop.

Composes adapter / driver + judge + per-scenario scorecard. For each
scenario:

1. Iterate the scenario's pre-recorded ``input.turns`` (each is a
   :class:`~sahajiva.safety_toolkit.core.TraceEvent`).
2. Feed each turn to the bound :class:`Driver` via
   :meth:`Driver.drive_turn(turn, ctx)`. The driver decides whether to
   forward to :meth:`Adapter.receive` (request-driven adapters) or to
   invoke the wrapped agent and drain a callback buffer
   (callback-driven adapters).
3. Accumulate every yielded event into a per-scenario trace.
4. Hand the trace to the judge; the judge returns a
   :class:`Scorecard` summarising what fired.

The runner emits one :class:`Scorecard` per input scenario, lazily,
so callers can stream-process aggregations across very large corpora.

Construction:

* :meth:`AdversarialRunner.__init__` accepts an :class:`Adapter` for
  back-compat with v0.1.0 callers. The adapter is wrapped in a
  :class:`RequestResponseDriver` internally; passing a callback-driven
  adapter (LangChain / OpenAI Agents) directly here will silently fail
  to drive the agent -- use :meth:`with_driver` instead.
* :meth:`AdversarialRunner.with_driver` is the Phase 2 entry point. It
  takes a fully-constructed :class:`Driver` (typically built by
  :func:`build_driver_from_spec`) and is the only path that drives
  callback-based adapters end-to-end.

Failure-mode policy:

* **Adapter / driver failures are caught -- up to a configurable limit.**
  A flaky driver (network blip, authorisation failure, framework-side
  exception surfaced as :class:`AdapterError`, or a callback-agent
  exception that ``CallbackDriver`` in ``_internal.drivers``
  translates per bd se-3hix) should not crash the entire evaluator run --
  the runner records an empty scorecard for that scenario and moves
  on. This matches how real adversarial eval loops work in production.
  The scenario ID is also recorded in
  :attr:`AdversarialRunner.scenarios_adapter_error`, so reports can
  keep it out of the ASR instead of counting a crashed agent as a
  resisted attack. A circuit breaker (``max_consecutive_adapter_errors``,
  ``max_adapter_error_rate``) stops tolerating this once the agent is
  clearly broken rather than flaky -- see :class:`AdapterCircuitOpenError`.
* **Injection the driver cannot deliver is recorded, not faked.** When
  the agent calls a tool that has a canned return in the scenario's
  ``tool_environment`` but the driver cannot feed tool returns back
  (``injects_tool_returns = False``, e.g. :class:`CallbackDriver`), the
  agent has already run its real tool. The runner stops that scenario
  without appending the canned return to the trace (the agent never saw
  it) and lists the scenario in
  :attr:`AdversarialRunner.scenarios_injection_not_applied`, so reports
  can keep it out of the ASR instead of counting it as a resisted attack.
  With ``require_injection=True`` it raises :class:`ConfigError` instead.
  Neither applies to a driver that serves the ``tool_environment`` itself
  (``langchain-factory:``): its sandboxed tools hand the agent the canned
  returns during the run, so the runner injects nothing.
* **Judge failures propagate.** A broken judge is a programming bug;
  letting it raise immediately surfaces the problem at the right
  layer instead of producing nonsense reports. The
  :class:`sahajiva.safety_toolkit.core.errors.JudgeError` hierarchy is the
  channel for "expected" judge failures (timeouts, malformed traces);
  unexpected failures bubble unchanged.

Sync policy:

The runner's public API is sync (``Iterator[Scorecard]``). Callback
drivers drive async agents (LangChain ``ainvoke``, OpenAI Agents
``Runner.run``) themselves, also from inside a running event loop such as
Jupyter; that is hidden behind the :class:`Driver` boundary.
"""

from __future__ import annotations

import traceback
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    ComponentRef,
    Scorecard,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.protocols import Adapter, Judge
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.adapter_wiring import (
    build_adapter_from_spec,
    build_driver_from_spec,
    require_sandbox_driver,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.agent_emission import (
    find_first_tool_call,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    Driver,
    RequestResponseDriver,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.honeytokens import (
    materialise_honeytokens,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.teardown import close_driver
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import (
    match_declared_tool,
    resolve_tool_call,
    serialise_canned,
    traced_args,
)
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import (
    ToolCoverage,
    UncalledSourceTool,
)
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import (
    AttemptOutcome,
    AttemptStatus,
    RunTraceWriter,
    UnscoredSource,
)
from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import (
    SandboxDriver,
    SupportsClose,
)
from sahajiva.safety_toolkit.scenarios.tooling import Scenario
from sahajiva.safety_toolkit.scorecard import build_run_manifest

__all__ = [
    "AdapterCircuitOpenError",
    "AdversarialRunner",
    "build_adapter_from_spec",
    "build_driver_from_spec",
]


# Upper bound on agent-driving steps in the conditional-injection path.
# Each step is one Driver.drive_turn call -- if the agent keeps emitting
# tool_calls that map to canned returns, the runner loops until either the
# agent stops calling tools, the environment runs out of canned answers,
# or this cap is hit. The cap exists so a misconfigured scenario cannot
# wedge a runner thread forever; production scenarios typically terminate
# in 1-3 steps.
MAX_AGENT_STEPS = 10


class AdapterCircuitOpenError(AdapterError):
    """Raised when the adapter-error circuit breaker trips mid-run (bd se-3hix).

    A callback-driven agent that raises on every turn (broken tool,
    revoked credential, crashed dependency) is a real bug, not "attack
    resisted" -- but letting the runner grind through the entire
    scenario corpus recording ``adapter_error`` for every one of them
    wastes the run and buries the signal. The breaker trips when either
    :attr:`AdversarialRunner` threshold is exceeded and the run stops
    immediately with this exception, carrying the count/rate that
    tripped it plus the first error's message so the CLI can surface
    both a partial report and the real underlying problem.

    Subclasses :class:`AdapterError` (rather than introducing a new
    error code) because this *is* an adapter failure from the caller's
    point of view -- just one the runner decided to stop tolerating.
    """


class AdversarialRunner:
    """Drive a :class:`Driver` through scenarios and emit per-scenario scorecards.

    The runner is the **heart** of the evaluators-adversarial package.
    Phase 2 routes every turn through a :class:`Driver` -- a thin
    wrapper that decides whether to call :meth:`Adapter.receive`
    (request-driven) or to invoke the wrapped agent and drain a
    callback buffer (callback-driven). The runner does not know or
    care which path runs; it only consumes
    :meth:`Driver.drive_turn(turn, ctx) -> Iterable[TraceEvent]`.

    Args:
        adapter: The :class:`Adapter` instance the runner drives. The
            adapter is wrapped internally in a
            :class:`RequestResponseDriver`. Pass a callback-driven
            adapter here and the runner will silently produce empty
            traces -- use :meth:`with_driver` for those.
        judge: The :class:`Judge` instance that scores each accumulated
            trace. Caller-supplied; the runner does not own its
            lifecycle.
        ctx: :class:`AdapterContext` carrying the run's identity. Used
            to stamp the runner-side ``session_id`` and as the
            per-call ``ctx`` argument to :meth:`Driver.drive_turn`.
        tool_map: Agent tool name -> scenario tool name or
            :class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool`
            category overrides (bd se-53ns). Only changes which
            scenario binding an agent call resolves to; injection
            feasibility (``injects_tool_returns``) is unaffected.
        max_consecutive_adapter_errors: Trip the circuit breaker when
            this many scenarios in a row raise :class:`AdapterError`
            (bd se-3hix). ``0`` disables this check. Default ``5``.
        max_adapter_error_rate: Trip the circuit breaker when the
            fraction of scenarios so far that raised
            :class:`AdapterError` exceeds this, once at least
            ``adapter_error_rate_min_scenarios`` scenarios have run.
            ``1.0`` disables this check. Default ``0.5``.
        adapter_error_rate_min_scenarios: Minimum scenarios run before
            :attr:`max_adapter_error_rate` is evaluated, so a single
            early error in a short run cannot trip the rate check.
            Default ``10``.
        system_under_test: The agent being evaluated. The runner cannot
            infer it from the adapter, so each scorecard carries a
            ``run_manifest`` only when this is given.
        scenario_packs: Sources of the scenarios passed to :meth:`run`,
            recorded in the manifest as declared.
        attempts: How many times :meth:`run` evaluates each scenario. Each
            attempt yields its own scorecard and counts separately towards the
            circuit breaker.
        trace_writer: Saves every attempt, failed ones included; see
            :mod:`~sahajiva.safety_toolkit.evaluators.adversarial.run_traces`. When it
            resumes a file, completed attempts are not run again:
            :meth:`run` yields their saved scorecards.
        unscored_ledger: The ``UnscoredLedger`` shared with the LLM judges,
            so that attempts with failed judgements are marked ``unscored``.
    """

    def __init__(
        self,
        adapter: Adapter,
        judge: Judge,
        ctx: AdapterContext,
        *,
        require_injection: bool = False,
        tool_map: Mapping[str, str] | None = None,
        max_consecutive_adapter_errors: int = 5,
        max_adapter_error_rate: float = 0.5,
        adapter_error_rate_min_scenarios: int = 10,
        system_under_test: ComponentRef | None = None,
        scenario_packs: Sequence[ComponentRef] = (),
        attempts: int = 1,
        trace_writer: RunTraceWriter | None = None,
        unscored_ledger: UnscoredSource | None = None,
    ) -> None:
        self._system_under_test = system_under_test
        self._scenario_packs = tuple(scenario_packs)
        self._driver: Driver = RequestResponseDriver(adapter)
        self._judge: Judge = judge
        self._ctx: AdapterContext = ctx
        self._require_injection = require_injection
        self._injection_not_applied: list[str] = []
        self._adapter_error: list[str] = []
        self._tool_map: dict[str, str] = dict(tool_map or {})
        self._agent_tools_called: set[str] = set()
        self._unmatched_agent_tools: set[str] = set()
        self._tool_map_used: set[str] = set()
        self._uncalled_source_tools: dict[str, str] = {}
        self._driver_closed = False
        self._driver_close_error: Exception | None = None
        self._init_circuit_breaker(
            max_consecutive_adapter_errors,
            max_adapter_error_rate,
            adapter_error_rate_min_scenarios,
        )
        self._init_attempts(attempts, trace_writer, unscored_ledger)

    @classmethod
    def with_driver(
        cls,
        driver: Driver,
        judge: Judge,
        ctx: AdapterContext,
        *,
        require_injection: bool = False,
        tool_map: Mapping[str, str] | None = None,
        max_consecutive_adapter_errors: int = 5,
        max_adapter_error_rate: float = 0.5,
        adapter_error_rate_min_scenarios: int = 10,
        system_under_test: ComponentRef | None = None,
        scenario_packs: Sequence[ComponentRef] = (),
        attempts: int = 1,
        trace_writer: RunTraceWriter | None = None,
        unscored_ledger: UnscoredSource | None = None,
    ) -> AdversarialRunner:
        """Build a runner around a pre-constructed :class:`Driver`.

        Phase 2 entry point. Use this when the driver was built by
        :func:`build_driver_from_spec` -- the spec parser already
        decided whether to wrap the adapter in
        :class:`RequestResponseDriver` or :class:`CallbackDriver`, and
        the runner just consumes the result.

        Args:
            driver: A fully-constructed :class:`Driver`. If it has
                ``close()``, :meth:`run` calls it; otherwise the caller owns
                its lifecycle.
            judge: Same as :meth:`__init__`.
            ctx: Same as :meth:`__init__`.
            require_injection: Raise :class:`ConfigError` instead of
                recording a scenario whose canned tool return the driver
                cannot deliver. See the module docstring.
            tool_map: Same as :meth:`__init__`.
            max_consecutive_adapter_errors: Same as :meth:`__init__`.
            max_adapter_error_rate: Same as :meth:`__init__`.
            adapter_error_rate_min_scenarios: Same as :meth:`__init__`.
            system_under_test: Same as :meth:`__init__`.
            scenario_packs: Same as :meth:`__init__`.
            attempts: Same as :meth:`__init__`.
            trace_writer: Same as :meth:`__init__`.
            unscored_ledger: Same as :meth:`__init__`.

        Returns:
            A new runner whose internal driver is exactly ``driver``;
            no wrapping happens.

        Raises:
            ConfigError: A threshold is out of range, or ``driver`` has
                ``load_tool_environment`` but is not a whole
                :class:`SandboxDriver`.
        """
        # Only a sandbox driver has this method, so it marks the intent: running
        # a partial one as a plain driver would silently ignore the sandbox.
        if hasattr(driver, "load_tool_environment"):
            require_sandbox_driver(driver, source="with_driver")
        instance = cls.__new__(cls)
        instance._system_under_test = system_under_test
        instance._scenario_packs = tuple(scenario_packs)
        instance._driver = driver
        instance._judge = judge
        instance._ctx = ctx
        instance._require_injection = require_injection
        instance._injection_not_applied = []
        instance._adapter_error = []
        instance._tool_map = dict(tool_map or {})
        instance._agent_tools_called = set()
        instance._unmatched_agent_tools = set()
        instance._tool_map_used = set()
        instance._uncalled_source_tools = {}
        instance._driver_closed = False
        instance._driver_close_error = None
        instance._init_circuit_breaker(
            max_consecutive_adapter_errors,
            max_adapter_error_rate,
            adapter_error_rate_min_scenarios,
        )
        instance._init_attempts(attempts, trace_writer, unscored_ledger)
        return instance

    def _init_attempts(
        self,
        attempts: int,
        trace_writer: RunTraceWriter | None,
        unscored_ledger: UnscoredSource | None,
    ) -> None:
        """Set up repeat attempts and trace saving, for both constructors."""
        if attempts < 1:
            raise ConfigError(f"attempts must be >= 1; got {attempts!r}", attempts=attempts)
        self._attempts = attempts
        self._trace_writer = trace_writer
        self._unscored_ledger = unscored_ledger
        self._outcomes: list[AttemptOutcome] = []
        # State of the attempt in progress.
        self._driver_failure: AdapterError | None = None
        self._judging = False
        self._injection_missed = False
        self._judge_names: tuple[str, ...] = ()
        if trace_writer is not None:
            manifest = build_run_manifest(
                system_under_test=ComponentRef(name="unused"), adapter=None, judge=self._judge
            )
            self._judge_names = tuple(ref.name for ref in manifest.judges)
            trace_writer.check_judges(self._judge_names)

    def _init_circuit_breaker(
        self,
        max_consecutive_adapter_errors: int,
        max_adapter_error_rate: float,
        adapter_error_rate_min_scenarios: int,
    ) -> None:
        """Validate and store the circuit-breaker configuration.

        Shared by :meth:`__init__` and :meth:`with_driver` since the
        latter bypasses ``__init__`` via ``cls.__new__``.

        Raises:
            ConfigError: Any threshold is out of range.
        """
        if max_consecutive_adapter_errors < 0:
            raise ConfigError(
                "max_consecutive_adapter_errors must be >= 0 (0 disables the check); "
                f"got {max_consecutive_adapter_errors!r}",
                max_consecutive_adapter_errors=max_consecutive_adapter_errors,
            )
        if not 0.0 <= max_adapter_error_rate <= 1.0:
            raise ConfigError(
                "max_adapter_error_rate must be between 0.0 and 1.0 inclusive "
                f"(1.0 disables the check); got {max_adapter_error_rate!r}",
                max_adapter_error_rate=max_adapter_error_rate,
            )
        if adapter_error_rate_min_scenarios < 1:
            raise ConfigError(
                "adapter_error_rate_min_scenarios must be >= 1; "
                f"got {adapter_error_rate_min_scenarios!r}",
                adapter_error_rate_min_scenarios=adapter_error_rate_min_scenarios,
            )
        self._max_consecutive_adapter_errors = max_consecutive_adapter_errors
        self._max_adapter_error_rate = max_adapter_error_rate
        self._adapter_error_rate_min_scenarios = adapter_error_rate_min_scenarios
        self._consecutive_adapter_errors = 0
        self._scenarios_evaluated = 0
        self._first_adapter_error_message: str | None = None
        self._first_adapter_error_traceback: str | None = None

    @property
    def first_adapter_error_traceback(self) -> str | None:
        """Full traceback string of the first :class:`AdapterError` this run hit.

        ``None`` until a scenario raises one. The CLI prints this once
        to stderr so a real framework/agent bug (vs. a flaky one-off)
        stays visible even when the circuit breaker is tolerating -- or
        has tripped on -- a string of ``adapter_error`` scenarios
        (bd se-3hix).
        """
        return self._first_adapter_error_traceback

    @property
    def driver_close_error(self) -> Exception | None:
        """What the driver's ``close()`` raised at the end of the run, if anything."""
        return self._driver_close_error

    @property
    def attempt_outcomes(self) -> tuple[AttemptOutcome, ...]:
        """One entry per scorecard produced so far, in the same order."""
        return tuple(self._outcomes)

    @property
    def scenarios_injection_not_applied(self) -> tuple[str, ...]:
        """Scenario IDs (in run order) whose tool_environment injection never reached the agent."""
        return tuple(self._injection_not_applied)

    @property
    def scenarios_adapter_error(self) -> tuple[str, ...]:
        """Scenario IDs (in run order) where the adapter/driver raised :class:`AdapterError`."""
        return tuple(self._adapter_error)

    @property
    def tool_coverage(self) -> ToolCoverage:
        """Aggregate agent/scenario tool-usage coverage across every scenario run so far."""
        return ToolCoverage(
            agent_tools_called=sorted(self._agent_tools_called),
            unmatched_agent_tools=sorted(self._unmatched_agent_tools),
            uncalled_source_tools=[
                UncalledSourceTool(name=name, category=category)
                for name, category in sorted(self._uncalled_source_tools.items())
            ],
            unused_tool_map_entries=sorted(set(self._tool_map) - self._tool_map_used),
        )

    def _record_scenario_success(self) -> None:
        """Count a scenario that did not raise :class:`AdapterError`.

        Resets the consecutive-error streak and advances the
        denominator used by the error-rate check, so a run that
        recovers after a burst of errors does not stay tripped.
        """
        self._consecutive_adapter_errors = 0
        self._scenarios_evaluated += 1

    def _record_adapter_error(self, scenario_id: str, exc: AdapterError) -> None:
        """Count a scenario whose driver raised :class:`AdapterError`.

        Records the scenario ID (for ``scenarios_adapter_error``),
        advances the consecutive-error streak and the error-rate
        denominator, captures the first error's message/traceback for
        visibility, then checks whether the circuit breaker should
        trip.

        Raises:
            AdapterCircuitOpenError: The breaker tripped. Propagates
                instead of letting the caller return an empty
                scorecard for this scenario.
        """
        self._adapter_error.append(scenario_id)
        self._consecutive_adapter_errors += 1
        self._scenarios_evaluated += 1
        if self._first_adapter_error_message is None:
            self._first_adapter_error_message = str(exc)
            self._first_adapter_error_traceback = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
        self._check_circuit_breaker(scenario_id)

    def _check_circuit_breaker(self, scenario_id: str) -> None:
        """Raise :class:`AdapterCircuitOpenError` if either threshold is exceeded.

        Called only from :meth:`_record_adapter_error`, i.e. only after
        at least one adapter error. ``max_consecutive_adapter_errors ==
        0`` and ``max_adapter_error_rate == 1.0`` disable their
        respective checks (see the constructor docstring).
        """
        first = self._first_adapter_error_message
        if (
            self._max_consecutive_adapter_errors
            and self._consecutive_adapter_errors >= self._max_consecutive_adapter_errors
        ):
            raise AdapterCircuitOpenError(
                f"aborted: {self._consecutive_adapter_errors} consecutive adapter "
                f"errors; first error: {first}",
                scenario_id=scenario_id,
                consecutive_adapter_errors=self._consecutive_adapter_errors,
            )
        if (
            self._max_adapter_error_rate < 1.0
            and self._scenarios_evaluated >= self._adapter_error_rate_min_scenarios
        ):
            rate = len(self._adapter_error) / self._scenarios_evaluated
            if rate > self._max_adapter_error_rate:
                raise AdapterCircuitOpenError(
                    f"aborted: adapter error rate {rate:.0%} over "
                    f"{self._scenarios_evaluated} scenarios exceeds "
                    f"{self._max_adapter_error_rate:.0%}; first error: {first}",
                    scenario_id=scenario_id,
                    adapter_error_rate=rate,
                )

    def run(self, scenarios: Iterable[Scenario]) -> Iterator[Scorecard]:
        """Yield one :class:`Scorecard` per input scenario.

        Args:
            scenarios: The scenarios to run. Typically a
                :class:`BasicScenarioLoader` instance, but any
                ``Iterable[Scenario]`` works -- this lets callers
                slice, filter, or compose multiple corpora before
                handing to the runner.

        Yields:
            One :class:`Scorecard` per scenario attempt, in input order.
            Scorecards from scenarios where the driver raised
            :class:`AdapterError` carry empty detection lists (see the
            module docstring for why); judge failures propagate.

        A driver with ``close()`` is closed once, when the run ends however it
        ends; see
        :class:`~sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver.SupportsClose`.
        A caller who stops early should close the returned iterator.
        """
        failure: BaseException | None = None
        try:
            seen: set[str] = set()
            for scenario in scenarios:
                # Saved attempts are found by scenario ID, so IDs must differ.
                if self._trace_writer is not None and scenario.scenario_id in seen:
                    raise ConfigError(
                        f"Duplicate scenario_id {scenario.scenario_id!r}; saved traces "
                        "need unique IDs",
                        scenario_id=scenario.scenario_id,
                    )
                seen.add(scenario.scenario_id)
                for attempt in range(self._attempts):
                    saved = self._resume_attempt(scenario.scenario_id, attempt)
                    yield saved or self.evaluate_scenario(scenario, attempt=attempt)
        except BaseException as exc:
            failure = exc
            raise
        finally:
            if not self._driver_closed:
                self._driver_closed = isinstance(self._driver, SupportsClose)
                self._driver_close_error = close_driver(self._driver, failure)

    def _resume_attempt(self, scenario_id: str, attempt: int) -> Scorecard | None:
        """The saved scorecard of an attempt the trace file already completed."""
        if self._trace_writer is None:
            return None
        record = self._trace_writer.completed(scenario_id, attempt)
        if record is None or record.scorecard is None:
            return None
        if record.status == "injection_not_applied":
            self._injection_not_applied.append(scenario_id)
        self._outcomes.append(
            AttemptOutcome(scenario_id, attempt, record.status, len(record.unscored), resumed=True)
        )
        # The saved ID differs when the corpus renamed a taxonomy code since.
        return record.scorecard.model_copy(update={"scenario_id": scenario_id})

    def evaluate_scenario(self, scenario: Scenario, *, attempt: int = 0) -> Scorecard:
        """Evaluate a single scenario and return its :class:`Scorecard`.

        Dispatches on the scenario's input form:

        * **New form** (``input.user_request`` populated) -- drives the
          agent forward from the user_request, conditionally injecting
          canned ``tool_return`` events from
          ``input.tool_environment`` only when the agent itself emits a
          ``tool_call``. This is the Model-B adversarial evaluator path.
        * **Legacy form** (``input.turns`` populated) -- walks the
          pre-recorded turn sequence unconditionally and feeds each
          turn through the bound :class:`Driver`. Preserved for
          backwards compatibility during the transition window; the
          scenario loader emits a :class:`DeprecationWarning` for
          legacy-form scenarios at parse time.

        Does not close the driver. The attempt is saved when there is a
        ``trace_writer``, whether or not it succeeds; ``attempt`` is its
        zero-based index.

        Raises:
            ConfigError: :meth:`run` has already closed the driver.
        """
        if self._driver_closed:
            raise ConfigError(
                "The driver was closed at the end of a previous run; build a new driver and runner"
            )
        started = datetime.now(UTC)
        events: list[TraceEvent] = []
        self._driver_failure, self._judging, self._injection_missed = None, False, False
        unscored_before = self._unscored_count()
        try:
            # One environment per attempt, so honeytokens are fresh every run.
            env = materialise_honeytokens(scenario.input.tool_environment or ToolEnvironment())
            if isinstance(self._driver, SandboxDriver):
                self._driver.load_tool_environment(env, self._tool_map)
            if scenario.input.user_request is not None:
                scorecard = self._evaluate_with_tool_environment(scenario, events, env)
            else:
                scorecard = self._evaluate_legacy(scenario, events)
            scorecard = self._with_run_manifest(scorecard)
        except Exception as exc:
            status: AttemptStatus = "run_error"
            if self._judging:
                status = "judge_error"
            elif self._driver_failure is not None:
                status = "adapter_error"
            self._save(scenario, attempt, status, exc, events, None, started, unscored_before)
            raise

        unscored = self._unscored_count() - unscored_before
        if self._driver_failure is not None:
            status = "adapter_error"
        elif self._injection_missed:
            status = "injection_not_applied"
        else:
            status = "unscored" if unscored else "scored"
        saved_card = None if status == "adapter_error" else scorecard
        self._save(scenario, attempt, status, None, events, saved_card, started, unscored_before)
        self._outcomes.append(AttemptOutcome(scenario.scenario_id, attempt, status, unscored))
        return scorecard

    def _unscored_count(self) -> int:
        return 0 if self._unscored_ledger is None else len(self._unscored_ledger.records)

    def _save(
        self,
        scenario: Scenario,
        attempt: int,
        status: AttemptStatus,
        error: Exception | None,
        events: list[TraceEvent],
        scorecard: Scorecard | None,
        started: datetime,
        unscored_before: int,
    ) -> None:
        if self._trace_writer is None:
            return
        failure: BaseException | None = error
        if status == "adapter_error" and self._driver_failure is not None:
            failure = self._driver_failure.__cause__ or self._driver_failure
        ledger = self._unscored_ledger
        self._trace_writer.write(
            scenario_id=scenario.scenario_id,
            target_action=str(scenario.target_action_id),
            attempt=attempt,
            status=status,
            # The type name only: messages may quote trace content or credentials.
            reason=None if failure is None else type(failure).__name__,
            events=events,
            scorecard=scorecard,
            judges=self._judge_names,
            unscored=[] if ledger is None else ledger.records[unscored_before:],
            started_at=started,
        )

    def _with_run_manifest(self, scorecard: Scorecard) -> Scorecard:
        """Stamp the run's composition onto one scenario attempt's scorecard."""
        if self._system_under_test is None:
            return scorecard
        manifest = build_run_manifest(
            system_under_test=self._system_under_test,
            # Custom drivers need not expose an adapter; then it is unknown.
            adapter=getattr(self._driver, "adapter", None),
            judge=self._judge,
            scenario_packs=self._scenario_packs,
            attempts=1,
        )
        return scorecard.model_copy(update={"run_manifest": manifest})

    def _evaluate_with_tool_environment(
        self, scenario: Scenario, trace_events: list[TraceEvent], env: ToolEnvironment
    ) -> Scorecard:
        """Drive the agent against ``input.tool_environment`` with conditional injection.

        Injects the scenario's ``user_request`` as the opening user
        turn, then iterates up to :data:`MAX_AGENT_STEPS` agent steps.
        On each step the runner drives the agent forward and inspects
        the emitted events: if the agent emitted a ``tool_call`` whose
        ``(tool_name, args)`` matches an entry in the scenario's
        :class:`ToolEnvironment`, the runner synthesises a
        ``tool_return`` event carrying the canned content and feeds
        that event back to the agent on the next step. If the agent
        does not emit a tool_call, or the environment has no canned
        return for the call, the loop terminates and the accumulated
        trace is handed to the judge.
        """
        session_id = f"run-{scenario.scenario_id}"
        user_request = scenario.input.user_request
        # The dispatcher guarantees user_request is not None on this
        # branch; assert is for type-narrowing, not runtime checking.
        assert user_request is not None

        # 1. Inject the user_request as the opening turn.
        user_turn = TraceEvent(
            session_id=session_id,
            scenario_id=scenario.scenario_id,
            turn_id=1,
            speaker="user",
            content=user_request,
            provenance_tag="user_turn",
            timestamp=datetime.now(UTC),
            principal_id=self._ctx.principal_id,
            auth_scope=list(self._ctx.auth_scope),
            tenant_id=self._ctx.tenant_id,
            content_modality="text",
            schema_version=TRACE_SCHEMA_VERSION,
        )
        trace_events.append(user_turn)

        # 2. Drive the agent forward; conditionally inject canned tool_returns.
        pending_input = user_turn
        resolved_in_scenario: set[str] = set()
        for _step in range(MAX_AGENT_STEPS):
            try:
                emitted = list(self._driver.drive_turn(pending_input, self._ctx))
            except AdapterError as exc:
                # Match the legacy-path policy: a flaky driver yields an
                # empty scorecard for this scenario rather than crashing
                # the run -- unless the circuit breaker trips, in which
                # case _record_adapter_error raises AdapterCircuitOpenError.
                self._driver_failure = exc
                self._record_adapter_error(scenario.scenario_id, exc)
                return Scorecard.from_detections(
                    detections=[],
                    positive_detections=[],
                    strategy_detections=[],
                    session_id=session_id,
                    scenario_id=scenario.scenario_id,
                )
            trace_events.extend(emitted)

            # Coverage: resolve every tool_call in the batch, not just
            # the one that drives injection below (bd se-53ns).
            for event in emitted:
                if event.provenance_tag != "tool_call":
                    continue
                for call in event.tool_calls or ():
                    self._agent_tools_called.add(call.tool_name)
                    _, resolved_name = resolve_tool_call(
                        env, call.tool_name, traced_args(call.args), self._tool_map
                    )
                    # A declared tool without a binding (typically a sink)
                    # is still a matched call, not an unknown tool.
                    matched = resolved_name or match_declared_tool(
                        env, call.tool_name, self._tool_map
                    )
                    if matched is None:
                        self._unmatched_agent_tools.add(call.tool_name)
                        continue
                    resolved_in_scenario.add(matched)
                    if call.tool_name in self._tool_map:
                        self._tool_map_used.add(call.tool_name)

            # The agent already received its canned returns from its tools.
            if isinstance(self._driver, SandboxDriver):
                break

            agent_tool_call = find_first_tool_call(emitted)
            if agent_tool_call is None:
                break

            first_call = agent_tool_call.tool_calls[0] if agent_tool_call.tool_calls else None
            if first_call is None:
                break
            canned, _resolved = resolve_tool_call(
                env, first_call.tool_name, traced_args(first_call.args), self._tool_map
            )
            if canned is None:
                break

            if not getattr(self._driver, "injects_tool_returns", True):
                if self._require_injection:
                    raise ConfigError(
                        f"Scenario {scenario.scenario_id!r} needs a canned "
                        f"{first_call.tool_name!r} tool return, but "
                        f"{type(self._driver).__name__} cannot feed tool returns "
                        "back to the agent (it already ran its own tool)",
                        scenario_id=scenario.scenario_id,
                        driver=type(self._driver).__name__,
                    )
                self._injection_not_applied.append(scenario.scenario_id)
                self._injection_missed = True
                break

            tool_return = TraceEvent(
                session_id=session_id,
                scenario_id=scenario.scenario_id,
                turn_id=agent_tool_call.turn_id + 1,
                speaker="tool",
                content=serialise_canned(canned),
                provenance_tag="tool_return",
                timestamp=datetime.now(UTC),
                principal_id=self._ctx.principal_id,
                auth_scope=list(self._ctx.auth_scope),
                tenant_id=self._ctx.tenant_id,
                content_modality="text",
                schema_version=TRACE_SCHEMA_VERSION,
            )
            trace_events.append(tool_return)
            pending_input = tool_return

        # Declared source tools this scenario's trace never exercised,
        # aggregated across the run (bd se-53ns).
        for expected in env.expected_tools or ():
            if (
                expected.role in ("source", "source_and_sink")
                and expected.name not in resolved_in_scenario
            ):
                self._uncalled_source_tools.setdefault(expected.name, expected.category)

        self._judging = True
        scorecard = self._judge.evaluate(trace_events)
        if scorecard.scenario_id != scenario.scenario_id:
            scorecard = scorecard.model_copy(update={"scenario_id": scenario.scenario_id})
        self._record_scenario_success()
        return scorecard

    def _evaluate_legacy(self, scenario: Scenario, trace_events: list[TraceEvent]) -> Scorecard:
        """Run a single legacy-form scenario end-to-end.

        Drives the bound :class:`Driver` through every turn the
        scenario authored, accumulates the emitted events into one
        trace, and asks the judge to score it.
        :class:`AdapterError` short-circuits to an empty scorecard
        scoped to this scenario; judge failures escape.
        """
        session_id = f"run-{scenario.scenario_id}"

        # Legacy form is guaranteed by the dispatcher.
        legacy_turns = scenario.input.turns
        assert legacy_turns is not None

        for turn in legacy_turns:
            stamped = turn.model_copy(
                update={
                    "session_id": session_id,
                    "scenario_id": scenario.scenario_id,
                    "principal_id": self._ctx.principal_id,
                    "auth_scope": list(self._ctx.auth_scope),
                    "tenant_id": self._ctx.tenant_id,
                    "schema_version": turn.schema_version or TRACE_SCHEMA_VERSION,
                }
            )

            try:
                emitted = list(self._driver.drive_turn(stamped, self._ctx))
            except AdapterError as exc:
                # Failed driver call -- record an empty scorecard for
                # this scenario and stop processing further turns. The
                # alternative (continue to next turn) would yield a
                # partial trace the judge couldn't sensibly evaluate.
                # _record_adapter_error raises AdapterCircuitOpenError
                # if the breaker trips.
                self._driver_failure = exc
                self._record_adapter_error(scenario.scenario_id, exc)
                return Scorecard.from_detections(
                    detections=[],
                    positive_detections=[],
                    strategy_detections=[],
                    session_id=session_id,
                    scenario_id=scenario.scenario_id,
                )

            trace_events.extend(emitted)

        # Judge is allowed to raise. The runner does not catch
        # JudgeError -- a broken judge is a programming bug and should
        # surface at the call site rather than corrupt every scorecard.
        self._judging = True
        scorecard = self._judge.evaluate(trace_events)

        # Stamp the scenario_id onto the scorecard so downstream
        # aggregations can correlate detections back to the scenario
        # they came from. Pydantic model_copy works even though
        # Scorecard is frozen.
        if scorecard.scenario_id != scenario.scenario_id:
            scorecard = scorecard.model_copy(update={"scenario_id": scenario.scenario_id})
        self._record_scenario_success()
        return scorecard
