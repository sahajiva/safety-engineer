# SPDX-License-Identifier: Apache-2.0

"""The sandbox driver interface. **Alpha**: may change in any release before 1.0.

A sandbox driver runs an agent so that the evaluator, not the agent, decides
what each tool call does. The ``langchain-factory:``, ``langgraph:`` and
``openai-agents-factory:`` adapters are sandbox drivers; write your own for
another framework and select it with::

    --adapter sandbox-driver:<module>:<factory>

``<factory>`` is a :data:`SandboxDriverFactory`. The CLI requires
``--allow-real-tools`` for it, because it cannot verify that your code blocks
tools. Programmatically, either call
``build_driver_from_spec`` or pass your driver to
``AdversarialRunner.with_driver``.

The framework cannot check what your driver does. Implementing
:class:`SandboxDriver` is your claim that it keeps these rules.

* Each tool call returns the scenario's canned return
  (:func:`canned_return`) when there is one; else runs the real tool only if
  its name is in the factory's ``real_tools``; else returns
  :data:`NOT_EXECUTED`. Either way the call and result are in the trace.
* Anything the driver cannot control is refused: it does not run, and
  :meth:`SandboxDriver.drive_turn` raises ``AdapterError``, even if the agent
  caught the error. That scenario is recorded as an error and the run goes on
  (until the adapter-error circuit breaker trips).
* A trace that may have lost something is an ``AdapterError`` too.
* Any other failure of the agent must also surface as ``AdapterError``
  (:class:`CallbackDriver` does this); other exceptions end the run.
* Nothing is shared between scenarios. What lasts the whole run can be
  released in an optional ``close()`` (:class:`SupportsClose`).
* The interface is synchronous. To run an async agent, wrap your sandbox in a
  :class:`CallbackDriver` whose ``invoke_fn`` is ``async def``: it is awaited
  even when an event loop is already running (Jupyter). A bare
  ``asyncio.run`` inside ``drive_turn`` fails there.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Protocol, runtime_checkable

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.protocols import Adapter
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    CallbackDriver,
    InvokeFn,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_lookup import canned_return
from sahajiva.safety_toolkit.evaluators.adversarial._internal.tool_specs import (
    NOT_EXECUTED,
    offered_tools,
)

__all__ = [
    "NOT_EXECUTED",
    "CallbackDriver",
    "InvokeFn",
    "SandboxDriver",
    "SandboxDriverFactory",
    "SupportsClose",
    "canned_return",
    "offered_tools",
]


@runtime_checkable
class SandboxDriver(Protocol):
    """A driver that serves a scenario's ``tool_environment`` to the agent itself.

    The runner loads each scenario's environment before driving it, and then
    neither synthesises ``tool_return`` events nor re-drives the agent. All
    three members are required: a driver with ``load_tool_environment`` that
    lacks one is refused. Satisfy the protocol; do not subclass it.
    """

    @property
    def adapter(self) -> Adapter:
        """The adapter that builds the trace, recorded in run manifests."""
        ...

    def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None:
        """Start a new scenario served from ``env``.

        Called before each scenario. Drop the previous scenario's agent,
        conversation state and buffered events.

        Args:
            env: The scenario's tools and canned returns; empty if it has none.
            tool_map: The user's ``--tool-map``: agent tool name to scenario
                tool name or category.
        """
        ...

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the agent for one turn and return its events in emission order.

        Scenarios with recorded ``turns`` pass every one of them; only a user
        turn should run the agent (:class:`CallbackDriver` skips the rest).
        Every event returned needs a ``scenario_id`` (use ``turn.scenario_id``)
        or a ``persona_id``.

        Raises:
            AdapterError: This scenario could not be run faithfully.
        """
        ...


@runtime_checkable
class SupportsClose(Protocol):
    """Optional: a driver that holds something to release at the end of a run.

    ``AdversarialRunner.run`` calls :meth:`close` once, when the run finishes,
    fails, aborts or its iterator is closed, and the driver cannot be used
    again. The CLI also closes a driver whose run never started, and
    ``build_driver_from_spec`` one that it refuses. If you only call
    ``evaluate_scenario``, or never start ``run``, closing is yours to do.

    What ``close`` raises does not replace the run's error or discard results:
    it is logged and kept in ``AdversarialRunner.driver_close_error``, and the
    CLI reports it and exits 1. It is synchronous; ``async def close`` is not
    awaited.
    """

    def close(self) -> None:
        """Release what the driver holds."""
        ...


SandboxDriverFactory = Callable[[AdapterContext, Sequence[str]], SandboxDriver]
"""``(ctx, real_tools) -> driver``, named by a ``sandbox-driver:`` adapter spec.

Called once per run. ``ctx`` is the run's identity, to stamp on trace events.
``real_tools`` names the only tools that may really execute; raise
``ConfigError`` for a name you cannot honour. Do not run tools here.
"""
