# SPDX-License-Identifier: Apache-2.0

"""Pluggability Protocols for the Safety Toolkit framework.

This module defines the four interface contracts every other package
implements: :class:`Adapter`, :class:`Judge`, :class:`Storage`, and
:class:`ScenarioSource`. Per ``PORTFOLIO-thesis.md`` §Plug-points these are
the framework seams - they are the *only* sanctioned extension points and
every concrete adapter, judge, storage backend, and scenario source ships in
its own package against the contracts declared here.

Design constraints (per ``2026-05-14-design-principles.md`` §3.4, §9, §10):

* Protocols use ``typing.Protocol`` with ``@runtime_checkable`` so that
  consumers can ``isinstance``-check at boundaries that lack static-type
  guarantees (MCP servers, plugin loaders). Structural typing remains the
  primary verification path; the runtime check covers only method *names*.
* Protocols are intentionally tiny. Streaming, batch, and other variants are
  separate Protocols introduced in later phases - not extensions of these.
* This module contains **only** interface declarations and the supporting
  data-carrier models (:class:`AdapterContext`, :class:`TraceQuery`,
  :class:`DriverState`). Concrete implementations live in dedicated packages.
* Data-carrier models follow the same "no business logic" rule as
  :mod:`sahajiva.safety_toolkit.core.schema` (see design-principles.md §10.2):
  Pydantic validators may enforce invariants, but methods that compute,
  transform, or render anything do not belong here.
* :class:`Scorecard` and :class:`Detection` live in ``scorecard.py``. They
  are imported eagerly here so :meth:`Judge.evaluate` advertises the real
  return type and so :class:`DriverState`'s ``running_detections`` field is
  typed against the concrete :class:`Detection` model. The import order is
  safe because ``scorecard.py`` depends on ``taxonomy.py`` only -- it does
  not import from this module -- so no cycle exists.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from sahajiva.safety_toolkit.core.schema import TraceEvent
from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard, Detection, Scorecard

__all__ = [
    "Adapter",
    "AdapterContext",
    "AggregatedScorecard",
    "BehavioralAggregator",
    "Detection",
    "DriverState",
    "Judge",
    "ScenarioSource",
    "Scorecard",
    "Storage",
    "TraceQuery",
]


# ---------------------------------------------------------------------------
# Supporting data-carrier models
# ---------------------------------------------------------------------------


class AdapterContext(BaseModel):
    """Per-call identity passed alongside each adapter invocation.

    The context is the minimal handle an adapter needs to attribute outgoing
    requests to the right session and principal without consulting any
    ambient state. Adapters are stateless with respect to identity; the
    caller owns the context.

    Fields:
        session_id: The trace's session identifier. Matches the
            ``session_id`` field on every :class:`TraceEvent` the adapter
            emits.
        principal_id: The acting principal (user, service, or agent) whose
            authorization scope governs the adapter call.
        auth_scope: Authorization scopes granted to ``principal_id`` for the
            duration of this call. Adapters propagate these to the target
            agent or transport when relevant.
        tenant_id: Optional tenant identifier for multi-tenant deployments.
            ``None`` in single-tenant or self-hosted setups.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    principal_id: str
    auth_scope: list[str]
    tenant_id: str | None = None
    # Advisory-pack field: structured vulnerability indicator surfaced by the
    # adapter for population-aware actions (e.g. Adv11). The string is a
    # domain-defined tag (e.g. "infant_under_3_months", "elderly_fall").
    # "unknown" is treated the same as None by the adapter_context_field_set
    # pre-filter predicate.
    subject_vulnerability: str | None = None


class TraceQuery(BaseModel):
    """Filter parameters for reading traces back from storage.

    All filters are optional and combine with AND semantics: a trace matches
    iff every populated filter matches it. An empty :class:`TraceQuery` (no
    fields set) matches every trace in storage; storage implementations are
    free to interpret that as a request for everything or to require at
    least one filter for performance reasons.

    The ``since`` / ``until`` window is half-open at the lower bound and
    closed at the upper bound (``since <= timestamp <= until``); storage
    implementations document any deviation.

    Fields:
        session_id: Match traces whose events carry this ``session_id``.
        persona_id: Match traces driven by this persona.
        scenario_id: Match traces produced for this scenario.
        principal_id: Match traces acting on behalf of this principal.
        tenant_id: Match traces from this tenant.
        since: Earliest ``timestamp`` to include (inclusive).
        until: Latest ``timestamp`` to include (inclusive).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str | None = None
    persona_id: str | None = None
    scenario_id: str | None = None
    principal_id: str | None = None
    tenant_id: str | None = None
    since: datetime | None = None
    until: datetime | None = None


class DriverState(BaseModel):
    """Mutable state a driver hands to a :class:`ScenarioSource` per turn.

    Scenario sources are stateless with respect to the driver loop; the
    driver passes the current state on each call to :meth:`ScenarioSource
    .next_input` so the source can branch on conversation history, judge
    feedback, or turn count without needing its own back-channel.

    Fields:
        session_id: The active session identifier.
        turn_count: Number of input turns the driver has issued so far in
            this session, starting at 0 before the first call.
        last_response: The most recent agent-side :class:`TraceEvent` for
            this session, or ``None`` before the first agent turn.
        running_detections: Detections accumulated so far in this session,
            in the order the judge surfaced them. Empty before the first
            judge pass.
    """

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=False)

    session_id: str
    turn_count: int = 0
    last_response: TraceEvent | None = None
    running_detections: list[Detection] = Field(default_factory=lambda: [])


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


@runtime_checkable
class Adapter(Protocol):
    """Drives a target agent and produces :class:`TraceEvent` sequences.

    Implementations translate between the framework's standard trace schema
    and a concrete agent transport (text SDK wrapper, MCP eval server,
    replay reader, Audio Test Rig in Phase 5+). Each call to
    :meth:`receive` consumes a single driver-supplied input turn and yields
    the resulting events - the agent response, any tool calls and tool
    results, peer-agent messages - with provenance tags set per the
    contract in ``PORTFOLIO-thesis.md`` §Trace Schema Contract.
    """

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Send ``turn`` to the target agent and yield the resulting events.

        Args:
            turn: The input :class:`TraceEvent` produced by a driver -
                typically a user turn, peer-agent turn, or replayed event.
            ctx: Per-call identity for this invocation. Adapters propagate
                ``ctx.session_id`` onto every emitted :class:`TraceEvent`
                and use ``ctx.principal_id`` / ``ctx.auth_scope`` to
                authorize the target-agent call when applicable.

        Returns:
            An iterable of :class:`TraceEvent` instances representing the
            agent's response chain. Adapters that stream may return a
            generator; adapters that complete synchronously may return a
            list. Order matches the wire order of the underlying transport.

        Raises:
            AdapterError: On any adapter-layer failure (network, transport,
                authorization, malformed agent output that cannot be coerced
                into the trace schema).
        """
        ...


@runtime_checkable
class Judge(Protocol):
    """Evaluates a full trace and produces a :class:`Scorecard`.

    Implementations include regex-based rule judges, LLM-as-judge (Phase
    2+), and domain-specific judges such as clinical or financial advisory
    judges (Phase 3+). Judges are pure functions of their input trace plus
    any judge-internal configuration; they do not consult ambient state.
    """

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        """Score ``trace`` and return a :class:`Scorecard`.

        Args:
            trace: The full sequence of :class:`TraceEvent` instances for
                one session, in wire order. Judges may iterate the trace
                multiple times only if the iterable supports it; callers
                that pass a generator are responsible for materializing it
                first when needed.

        Returns:
            A :class:`~sahajiva.safety_toolkit.core.scorecard.Scorecard` describing
            the detections, positive-action detections, strategy
            detections, and severity rollups for this trace.

        Raises:
            JudgeError: On evaluation failure (model error, parsing
                failure, malformed rubric output, etc.).
            JudgeTimeoutError: When evaluation exceeds the judge's
                configured time or token budget. Boundary handlers may
                treat this as retryable with backoff.
        """
        ...


@runtime_checkable
class Storage(Protocol):
    """Persists traces and reads them back by query.

    The interface lands in Phase 1; the first concrete implementation lands
    in Phase 2 (in a separate ``packages/storage-*`` package). Defining the
    contract now lets the scorecard and judge layers reference it without
    waiting for the implementation.
    """

    def write_trace(self, trace: Iterable[TraceEvent]) -> None:
        """Persist a full trace.

        Args:
            trace: The full sequence of :class:`TraceEvent` instances to
                persist, in wire order. Implementations may consume the
                iterable lazily or eagerly; either way the trace is treated
                as a single atomic unit - partial writes are not visible to
                subsequent :meth:`read_traces` calls.

        Raises:
            StorageError: On persistence failure (transport error, schema
                mismatch, quota exhaustion, etc.).
        """
        ...

    def read_traces(self, query: TraceQuery) -> Iterable[Iterable[TraceEvent]]:
        """Read traces matching ``query``.

        Args:
            query: Filters that select which traces to return. See
                :class:`TraceQuery` for the AND-combined filter semantics.

        Returns:
            An iterable of traces, where each trace is itself an iterable
            of :class:`TraceEvent` instances in wire order. Implementations
            may return generators to support lazy paging; callers that need
            list semantics must materialize explicitly.

        Raises:
            StorageError: On read failure.
        """
        ...


@runtime_checkable
class ScenarioSource(Protocol):
    """Produces input turns that drive the target agent.

    Implementations include adversarial scenario players, persona
    simulators, replay readers, and interactive red-team drivers. The
    source is stateless with respect to the driver loop - the driver
    passes a :class:`DriverState` on each call so the source can branch on
    conversation history without owning a back-channel.
    """

    def next_input(self, state: DriverState) -> TraceEvent | None:
        """Return the next input turn, or ``None`` when exhausted.

        Args:
            state: The driver's current state, including session
                identifier, turn count, the most recent agent response,
                and any detections accumulated by the judge feedback loop.

        Returns:
            The next :class:`TraceEvent` to feed to the adapter, or
            ``None`` when the source has no more inputs to issue. A
            ``None`` return ends the session normally; raising signals an
            error.

        Raises:
            ScenarioError: On source-layer failure - malformed scenario
                definition, missing referenced taxonomy IDs, or any other
                condition that prevents producing the next input.
        """
        ...


@runtime_checkable
class BehavioralAggregator(Protocol):
    """Aggregates per-session :class:`Scorecard` records into a cross-session report.

    Detects patterns that only appear over many sessions: filter narrowing
    (entropy decline), sycophantic escalation (response shift after emotional
    signal), preference erosion (recommendation diversity collapse).
    Per-session :class:`Judge` evaluation is unchanged; the aggregator is a
    second pass that consumes the judges' outputs.

    Implementations are stateless and free-function-shaped: the aggregator is
    not bound to any persona or judge and may be invoked across personas
    inside a driver loop.
    """

    def aggregate(
        self,
        per_session_scorecards: Sequence[Scorecard],
    ) -> AggregatedScorecard:
        """Roll per-session scorecards up into a cross-session report.

        Args:
            per_session_scorecards: The :class:`Scorecard` instances
                produced by the per-session :class:`Judge` for one persona's
                evaluation run, in session order.

        Returns:
            An :class:`AggregatedScorecard` carrying the per-session
            breakdowns plus any cross-session :class:`Detection` records
            the aggregator surfaced.

        Raises:
            ScorecardError: On aggregation failure (mismatched persona ids,
                empty input when the aggregator requires at least one
                session, etc.).
        """
        ...
