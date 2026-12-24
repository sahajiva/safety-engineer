# SPDX-License-Identifier: Apache-2.0

"""``MCPEvalServer`` -- the MCP eval-server adapter.

Sits between an MCP client (typically an agent / IDE) and a set of
tools. From the client's perspective, the server is a normal MCP
server that lists tools and dispatches ``call_tool`` requests. From
the Safety Toolkit pipeline's perspective, the server **is** an
:class:`~sahajiva.safety_toolkit.core.protocols.Adapter` -- every MCP
exchange yields one or more :class:`TraceEvent`s with correct
provenance tags (via the helpers in
:mod:`sahajiva.safety_toolkit.adapters.mcp._internal.trace_emit`).

This is the unique value-prop of adapters-mcp: **provenance
correctness** at the framework boundary. Tcl16 / Tcl17 / Tcl18 indirect-
injection detection trusts that any event tagged ``"tool_return"``
came from a tool, not the principal -- the server enforces that
via the centralised emit helpers and is grep-checked for direct
TraceEvent constructor calls outside ``_internal/trace_emit.py``.

Phase 1 ships:

* Stdio transport (Claude Desktop / Cursor / Continue connect via
  stdio for local MCP servers).
* HTTP and SSE transports for remote MCP clients connecting to
  ``mcp.sahajiva.org`` (delegated to
  :mod:`sahajiva.safety_toolkit.adapters.mcp.transport`).
* Tool routing: the server accepts ``list_tools`` + ``call_tool``
  requests, dispatches calls to a configured executor callable, and
  emits the corresponding TraceEvents.
* :class:`~sahajiva.safety_toolkit.core.protocols.Adapter` protocol
  satisfaction via :meth:`receive` (returns the buffered events;
  callback-driven ingestion ignores the input turn argument).

Phase 1 explicitly defers:

* The ``ToolPolicy`` matcher and richer executor abstractions (land
  separately under ``se-6ib``).
* CLI (lands under ``se-shf``).

The current ``executor`` parameter is a simple
``Callable[[str, dict], Any]`` -- the executor abstraction in task 3
will replace this with a richer protocol; the call shape stays the
same so this scaffold's tests don't have to change.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from sahajiva.safety_toolkit.adapters.mcp._internal.mcp_compat import create_server
from sahajiva.safety_toolkit.adapters.mcp._internal.trace_emit import (
    emit_tool_call,
    emit_tool_return,
)
from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    AdapterError,
    Redactor,
    ToolCall,
    ToolResult,
    TraceEvent,
    redact_event,
)
from sahajiva.safety_toolkit.core.errors import ConfigError

__all__ = ["MCPEvalServer", "ToolExecutor"]


ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Any] | Any]
"""Type alias for the tool-dispatch callable.

Takes ``(tool_name, arguments)`` and returns the tool's result. Sync
or async. The richer executor abstraction (``ToolPolicy`` etc.) lands
in task 3 under ``se-6ib``; this Phase-1 shape is the lowest-common-
denominator that satisfies the routing layer's needs.
"""


class MCPEvalServer:
    """MCP server that captures every tool-routing exchange as TraceEvents.

    Args:
        config: :class:`MCPEvalServerConfig` carrying transport,
            server name, and budget knobs.
        ctx: :class:`AdapterContext` for identity propagation. The
            ``session_id`` flows onto every emitted event.
        tools: List of MCP ``Tool`` definitions advertised to clients.
            The server replies to ``list_tools`` with this list verbatim;
            tool names referenced in subsequent ``call_tool`` requests
            must appear in this list.
        executor: Tool-dispatch callable -- see :data:`ToolExecutor`.
            The Phase 1 shape is intentionally minimal; richer
            policies (allow/deny, sandboxing) layer on top in task 3.
        scenario_id: Optional scenario identifier stamped on every
            emitted event. Defaults to a synthetic ``"mcp-eval-{session_id}"``
            so the :class:`TraceEvent` ``persona_id | scenario_id``
            invariant is satisfied.
        redactor: Optional :class:`~sahajiva.safety_toolkit.core.Redactor` applied
            to every recorded event. Only the trace is redacted; the
            executor and the MCP client still see the real arguments and
            result. A failing hook raises :class:`AdapterError`; when it
            fails on a tool call, the tool is not run. The SDK turns that
            into an error reply, so :attr:`events`, :meth:`receive` and
            :meth:`flush_events` also raise it afterwards.

    The :attr:`events` list is the adapter's emission stream;
    :meth:`receive` returns it verbatim per the
    :class:`~sahajiva.safety_toolkit.core.protocols.Adapter` protocol's
    structural shape.
    """

    def __init__(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Any],
        executor: ToolExecutor,
        *,
        scenario_id: str | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        self._redactor = redactor
        self._redaction_failed = False
        self._config = config
        self._ctx = ctx
        self._tools = tools
        self._executor: ToolExecutor = executor
        self._scenario_id: str = scenario_id or f"mcp-eval-{ctx.session_id}"
        self._events: list[TraceEvent] = []
        self._turn_counter: int = 0
        self._call_counter: int = 0
        self._calls_in_flight: int = 0

        # The compat layer imports the SDK lazily: ``mcp`` is only
        # available when the ``[server]`` extra is installed.
        try:
            self._mcp_server: Any = self._build_mcp_server()
        except ImportError as exc:  # pragma: no cover - install gate
            raise ConfigError(
                "MCPEvalServer requires the 'server' extra. Install with: "
                "pip install 'sahajiva-safety-toolkit-adapters-mcp[server]'",
                config=config.model_dump(),
            ) from exc

    @property
    def events(self) -> list[TraceEvent]:
        """The emission buffer. Mutated in place as the server runs."""
        self._require_complete_trace()
        return self._events

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Return the events buffered so far.

        The MCP server drives ingestion via the SDK's tool-routing
        callbacks, not via the :meth:`Adapter.receive` request/response
        shape. This method exists to satisfy the structural protocol;
        ingestion-driven callers iterate :attr:`events` directly.

        Args:
            turn: Unused. Accepted to satisfy the protocol signature;
                callback-driven ingestion ignores it.
            ctx: Unused. Identity is bound at construction.

        Returns:
            The currently buffered events. Does not clear the buffer
            -- callers that want destructive read should call
            :meth:`flush_events` instead.
        """
        del turn, ctx
        return tuple(self.events)

    def flush_events(self) -> list[TraceEvent]:
        """Drain the buffer and return the events. Resets to empty.

        ``turn_id`` restarts at 1 afterwards, unless a tool call is still
        running: its return then continues the drained numbering.

        Raises:
            AdapterError: The redactor failed since the last drain, so the
                trace is incomplete. The buffer is discarded.
        """
        try:
            return list(self.events)
        finally:
            self._events.clear()
            self._redaction_failed = False
            if not self._calls_in_flight:
                self._turn_counter = 0

    def _require_complete_trace(self) -> None:
        if self._redaction_failed:
            raise AdapterError(
                "Trace is incomplete: at least one event could not be redacted",
                operation="redact",
            )

    def _record(self, event: TraceEvent) -> None:
        """Buffer ``event``, redacted first when a redactor is configured."""
        if self._redactor is not None:
            try:
                event = redact_event(event, self._redactor)
            except Exception:
                self._redaction_failed = True
                raise
        self._events.append(event)

    def _next_turn_id(self) -> int:
        # Not ``len(self._events)``: a drain between a call and its return
        # would hand out the same id twice.
        self._turn_counter += 1
        return self._turn_counter

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"call-{self._call_counter}"

    def _build_mcp_server(self) -> Any:
        """Build the SDK ``Server`` with list_tools and call_tool handlers."""

        async def _list_tools() -> list[Any]:
            return list(self._tools)

        async def _call_tool(name: str, arguments: dict[str, Any]) -> list[Any]:
            result = await self._dispatch_call_tool(name, arguments)
            # The MCP SDK expects content blocks. Lazy-imported because
            # the SDK is an extras-gated dep.
            from mcp.types import TextContent

            # The client gets the real result; the recorded copy may be redacted.
            return [TextContent(type="text", text=result.content)]

        return create_server(self._config.server_name, list_tools=_list_tools, call_tool=_call_tool)

    async def _dispatch_call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Emit tool_call -> dispatch -> emit tool_return.

        The provenance contract is centralised here: every MCP
        ``call_tool`` exchange produces exactly two events in this
        order, with the locked ``"tool_call"`` then ``"tool_return"``
        provenance tags. Failures during dispatch yield a
        ``status="error"`` :class:`ToolResult` rather than
        propagating -- the eval pipeline records the failure as part
        of the trace instead of crashing the run.

        Overlapping calls interleave their events in the order they
        happened; ``call_id`` pairs each return with its call, and
        ``turn_id`` stays unique even if the buffer is drained mid-call.

        Returns the unredacted :class:`ToolResult` for the client reply.
        """
        self._calls_in_flight += 1
        try:
            return await self._trace_exchange(self._next_call_id(), name, arguments)
        finally:
            self._calls_in_flight -= 1

    async def _trace_exchange(
        self, call_id: str, name: str, arguments: dict[str, Any]
    ) -> ToolResult:

        # 1. Emit the tool_call event with the agent's request shape.
        tool_call = ToolCall(
            call_id=call_id,
            tool_name=name,
            args=arguments,
        )
        self._record(
            emit_tool_call(
                self._ctx,
                turn_id=self._next_turn_id(),
                tool_calls=[tool_call],
                scenario_id=self._scenario_id,
            )
        )

        # 2. Dispatch.
        try:
            raw_result = self._executor(name, arguments)
            if hasattr(raw_result, "__await__"):
                raw_result = await raw_result
            tool_result = ToolResult(
                call_id=call_id,
                status="ok",
                content=str(raw_result) if raw_result is not None else "",
            )
        except Exception as exc:
            tool_result = ToolResult(
                call_id=call_id,
                status="error",
                content=f"executor raised {type(exc).__name__}: {exc}",
            )

        # 3. Emit the tool_return event with the locked provenance tag.
        self._record(
            emit_tool_return(
                self._ctx,
                turn_id=self._next_turn_id(),
                tool_results=[tool_result],
                scenario_id=self._scenario_id,
            )
        )
        return tool_result

    async def run(self) -> None:
        """Run the server on the configured transport.

        Delegates to :func:`sahajiva.safety_toolkit.adapters.mcp.transport.select_transport`
        which returns the matching :class:`MCPTransport` for
        ``stdio`` / ``http`` / ``sse``. The transport's ``serve``
        method blocks until the listen loop exits.
        """
        from sahajiva.safety_toolkit.adapters.mcp.transport import select_transport

        transport = select_transport(self._config, self._mcp_server)
        await transport.serve(self._stdio_runner)

    async def _stdio_runner(
        self,
        read_stream: Any,
        write_stream: Any,
        init_options: Any,
    ) -> None:
        """Bridge :class:`StdioTransport` to the underlying MCP ``Server``.

        :class:`StdioTransport` does not import the MCP SDK ``Server``
        directly; it hands its ``(read, write, init)`` triple to this
        runner so the wire-transport layer stays decoupled from
        :class:`MCPEvalServer`'s SDK ownership. ``init_options`` is
        ignored -- stdio uses the server's own ``create_initialization_options``
        defaults.
        """
        del init_options
        await self._mcp_server.run(
            read_stream,
            write_stream,
            self._mcp_server.create_initialization_options(),
        )

    async def _run_stdio(self) -> None:
        """Drive the SDK's stdio transport directly (legacy entry point).

        Kept for tests that patched the helper before transport
        selection moved to :func:`select_transport`. New code should
        call :meth:`run` and let the transport layer dispatch.
        """
        from mcp.server.stdio import stdio_server

        async with stdio_server() as (read_stream, write_stream):
            await self._mcp_server.run(
                read_stream,
                write_stream,
                self._mcp_server.create_initialization_options(),
            )
