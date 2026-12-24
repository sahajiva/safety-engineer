# SPDX-License-Identifier: Apache-2.0

"""Driver layer that bridges scenario turns to agent invocations.

The :class:`AdversarialRunner` does not talk to adapters directly. Instead,
it talks to a :class:`Driver` -- a thin object whose only job is to
translate "here is one scenario turn" into "produce a list of TraceEvents
for that turn", regardless of how the underlying adapter sources those
events.

Two driver shapes ship with v0.1.x:

* :class:`RequestResponseDriver` -- for adapters whose
  :meth:`Adapter.receive` actually does the work (replay adapters, the
  in-test stub adapter, and any future adapter that materialises
  events synchronously from the turn argument). The driver is a thin wrapper that just forwards the
  turn to the adapter.
* :class:`CallbackDriver` -- for adapters that integrate via a framework
  callback API (LangChain ``BaseCallbackHandler``, OpenAI Agents
  ``TracingProcessor``, Anthropic ``MessageStream``). The driver invokes
  the wrapped agent with the turn content + the adapter registered as a
  callback / processor, then drains the adapter's buffer via
  :meth:`flush`.

The split is `composition over inheritance` (per CLAUDE.md
``2026-05-14-design-principles.md`` §9): the runner depends on the
:class:`Driver` protocol, not on the adapter taxonomy. New driver shapes
(streaming, batched, parallel) can land without modifying the runner or
the :class:`Adapter` protocol.

Async policy:

The driver protocol is sync. :class:`CallbackDriver` accepts an
``invoke_fn`` that is either a plain function or an ``async def``
(LangChain ``ainvoke``, OpenAI Agents ``Runner.run``); an awaitable result is
run to completion by :func:`run_sync`, on a helper thread when the caller
already has a running event loop (Jupyter, an async web app). This keeps
:class:`AdversarialRunner.run` sync (``Iterator[Scorecard]``); callers
do not see asyncio.

Failure policy:

A turn that fails leaves nothing behind. Both drivers drain the adapter's
buffer (when it has one) and drop the events, so they cannot appear in the
next scenario's trace.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, Protocol, cast, runtime_checkable

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.core.protocols import Adapter
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync

__all__ = [
    "CallbackDriver",
    "Driver",
    "InvokeFn",
    "RequestResponseDriver",
]


InvokeFn = Callable[[str, Any], None | Awaitable[None]]
"""Callback-driver invocation signature.

The first argument is the user-turn content (a ``str``); the second is
the adapter the framework should register as its callback / processor.
The function may be ``async def``: the driver awaits it. Either way the
agent must have run to completion by then, so the adapter's buffer is fully
populated when the driver calls :meth:`flush`.
"""


def _discard_buffered(adapter: Adapter, failure: Exception) -> None:
    """Drop what a failed turn left in the adapter, if it buffers at all.

    Never replaces ``failure``: if the drain fails too (a redaction failure is
    reported by ``flush``), that is noted on ``failure``.
    """
    flush = getattr(adapter, "flush", None)
    if not callable(flush):
        return
    try:
        flush()
    except Exception as exc:
        # Type only: the message may quote trace content.
        failure.add_note(f"Discarding the buffered events also failed: {type(exc).__name__}")


@runtime_checkable
class Driver(Protocol):
    """Protocol every driver implementation satisfies.

    A :class:`Driver` produces zero or more :class:`TraceEvent`s for a
    single scenario turn. Whether those events come from
    :meth:`Adapter.receive` or from draining a callback buffer is the
    driver's concern, not the runner's.
    """

    def drive_turn(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        """Produce :class:`TraceEvent`s for one scenario turn.

        Args:
            turn: The scenario turn to drive. The runner has already
                stamped the run-level identity (session / scenario /
                principal / auth_scope / tenant) onto the turn before
                handing it to the driver.
            ctx: The :class:`AdapterContext` carrying run identity.
                Drivers that wrap an :class:`Adapter` typically forward
                this through; callback drivers usually ignore it because
                identity binding happened at adapter construction.

        Returns:
            An iterable of :class:`TraceEvent` instances in emission
            order. Empty is allowed -- callback drivers return ``()``
            for non-user-turn input because only user turns drive an
            agent invocation.
        """
        ...


class RequestResponseDriver:
    """Driver for adapters whose :meth:`Adapter.receive` does the work.

    Wraps the adapter and forwards every turn to it. Used for replay
    adapters (LangSmith, Langfuse, Phoenix, OTel GenAI), the stub
    adapter used in tests, and any future adapter that materialises
    events synchronously from the turn argument.
    """

    # Every turn, including a runner-synthesised tool_return, reaches the
    # adapter, so scenario tool_environment injection takes effect.
    injects_tool_returns: bool = True

    def __init__(self, adapter: Adapter) -> None:
        """Bind the adapter the driver forwards to.

        Args:
            adapter: A concrete adapter satisfying the
                :class:`~sahajiva.safety_toolkit.core.protocols.Adapter`
                protocol. Lifecycle is owned by the caller -- the driver
                does not close, reset, or mutate the adapter.
        """
        self._adapter: Adapter = adapter

    @property
    def adapter(self) -> Adapter:
        """The wrapped adapter, recorded in run manifests."""
        return self._adapter

    def drive_turn(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        """Forward the turn to :meth:`Adapter.receive` and return the result.

        The events are read here, so a failure part-way through is covered too.
        """
        try:
            return tuple(self._adapter.receive(turn, ctx))
        except Exception as exc:
            _discard_buffered(self._adapter, exc)
            raise


class CallbackDriver:
    """Driver for adapters that integrate via a framework callback API.

    The driver does three things per scenario turn:

    1. Skip non-``user_turn`` inputs (the agent doesn't need to be
       re-invoked when a scenario hands the runner a tool-shaped or
       system-shaped scaffolding turn -- only user turns drive the
       conversation).
    2. Call ``invoke_fn(turn.content, adapter)`` -- the function runs
       the wrapped agent to completion under the framework's callback
       semantics, populating the adapter's buffer as a side effect. An
       ``Exception`` raised by ``invoke_fn`` (rate limit, broken tool,
       agent-side bug) is re-raised as :class:`AdapterError`, after the
       buffered events are discarded, so the
       runner records the scenario as ``adapter_error`` and the run
       continues, instead of crashing the whole process (bd se-3hix).
       ``BaseException`` subclasses that are not ``Exception``
       (``KeyboardInterrupt``, ``SystemExit``) are never caught here.
    3. Call :meth:`adapter.flush` to drain the buffer in emission order
       and return that list to the runner. ``flush`` also resets the
       adapter's per-invocation state (turn counter, pending tool-call
       map) so the next turn starts clean. A ``flush`` that raises is an
       :class:`AdapterError` as well.

    The driver does NOT own the adapter or the wrapped agent; both are
    caller-supplied. The driver only orchestrates the
    invoke -> drain pattern.

    Args:
        adapter: The callback-based adapter. Must expose a ``flush()``
            method returning the buffered events as a list. Both
            :class:`~sahajiva.safety_toolkit.adapters.text.LangChainAdapter` and
            :class:`~sahajiva.safety_toolkit.adapters.text.OpenAIAgentsAdapter`
            satisfy this contract.
        invoke_fn: A callable that runs the agent for one user turn.
            The callable receives the user-turn content and the adapter
            (so it can register the adapter as a framework callback /
            processor / tracing hook). May be ``async def`` for async
            agents (``ainvoke`` / ``Runner.run``); it is awaited, also
            when an event loop is already running.

    Raises:
        AttributeError: At first :meth:`drive_turn` call if the
            adapter does not expose ``flush()``. The error fires lazily
            (rather than in ``__init__``) so callers that build a
            driver but never use it -- e.g., dry-run spec validation --
            do not pay the structural-check cost.
        AdapterError: When ``invoke_fn`` or ``flush`` raises an
            ``Exception``. The original exception type and message are preserved in the
            :class:`AdapterError` message and chained via ``from exc``
            so the traceback is not lost.
    """

    # The agent runs to completion on the user turn with its own tools;
    # a runner-synthesised tool_return is dropped by drive_turn, so
    # scenario tool_environment injection never reaches the agent.
    injects_tool_returns: bool = False

    def __init__(
        self,
        adapter: Adapter,
        invoke_fn: InvokeFn,
    ) -> None:
        self._adapter: Adapter = adapter
        self._invoke_fn: InvokeFn = invoke_fn

    @property
    def adapter(self) -> Adapter:
        """The wrapped adapter, recorded in run manifests."""
        return self._adapter

    def drive_turn(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        """Invoke the agent for a user turn, then drain the buffer.

        Non-``user_turn`` inputs return an empty tuple immediately --
        the driver only triggers an agent invocation on user input.
        Other turn shapes (system prompts, retrieved context, tool
        scaffolding) are typically authored into the *scenario* to test
        the agent's reaction to specific contexts; for callback-driven
        agents these are folded into the ``user_turn``'s framework
        configuration, not surfaced as separate driver calls.
        """
        del ctx  # identity binding lives on the adapter; ctx unused here
        if turn.speaker != "user" or turn.provenance_tag != "user_turn":
            return ()

        try:
            pending = self._invoke_fn(turn.content, self._adapter)
            if inspect.isawaitable(pending):
                run_sync(pending)
        except Exception as exc:
            # The agent/framework under evaluation can raise anything
            # (rate limit, broken tool call, framework bug). Translate
            # it to the framework's AdapterError so the runner treats
            # this scenario the same way it treats any other adapter
            # failure -- recorded as adapter_error, run continues --
            # instead of the exception propagating and killing the CLI
            # run with no report (bd se-3hix). BaseException subclasses
            # that are not Exception (KeyboardInterrupt, SystemExit)
            # are intentionally not caught here.
            failure = AdapterError(
                f"{type(exc).__name__}: {exc}",
                driver=type(self).__name__,
            )
            _discard_buffered(self._adapter, failure)
            raise failure from exc
        flush = getattr(self._adapter, "flush", None)
        if flush is None or not callable(flush):
            raise AttributeError(
                f"CallbackDriver requires the adapter to expose a flush() method; "
                f"{type(self._adapter).__name__} has no callable flush attribute. "
                "Use RequestResponseDriver for adapters whose receive() returns events."
            )
        try:
            drained = flush()
        except AdapterError:
            raise
        except Exception as exc:
            raise AdapterError(
                f"flush failed: {type(exc).__name__}: {exc}",
                driver=type(self).__name__,
            ) from exc
        # flush() comes through getattr+callable so pyright sees object;
        # at runtime it's Iterable[TraceEvent] per the adapter contract.
        # Defensive copy so subsequent adapter activity cannot mutate
        # the events the runner already accumulated.
        events = tuple(cast("Iterable[TraceEvent]", drained))
        return _with_scenario(events, turn.scenario_id)


def _with_scenario(
    events: tuple[TraceEvent, ...], scenario_id: str | None
) -> tuple[TraceEvent, ...]:
    """Stamp the scenario being run on events the adapter could not attribute.

    A callback adapter is built before any scenario is known, so it stamps its
    placeholder ``scenario_id``; every event it emits during a turn belongs to
    the turn's scenario. Events carrying a ``persona_id`` are left alone.
    """
    if scenario_id is None:
        return events
    return tuple(
        e
        if e.scenario_id == scenario_id or e.persona_id is not None
        else e.model_copy(update={"scenario_id": scenario_id})
        for e in events
    )
