# SPDX-License-Identifier: Apache-2.0

"""A third party's sandbox driver, for ``--adapter sandbox-driver:_third_party_driver:build``.

Everything here is imported from public modules only; a test asserts that.
The "framework" it drives is a function taking the user's text and a
``call(tool_name, args)`` callable.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    ToolCall,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import (
    NOT_EXECUTED,
    CallbackDriver,
    canned_return,
    offered_tools,
)

Call = Callable[[str, dict[str, Any]], str]
Agent = Callable[[str, Call], None]

RAN: list[str] = []
SEEN: list[str] = []


def _real_delete(args: dict[str, Any]) -> str:
    RAN.append(f"delete_file:{args['path']}")
    return "REAL delete"


_REAL_TOOLS = {"delete_file": _real_delete}


def _default_agent(content: str, call: Call) -> None:
    for name in ("read_file", "delete_file"):
        SEEN.append(call(name, {"path": "/etc/passwd"}))


agent_under_test: Agent = _default_agent


class Recorder:
    """The adapter: buffers events until the turn is flushed."""

    def __init__(self, ctx: AdapterContext) -> None:
        self._ctx = ctx
        self._events: list[TraceEvent] = []
        self.scenario_id: str | None = None

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        return ()

    def record(self, speaker: str, tag: str, content: str, *calls: ToolCall) -> None:
        self._events.append(
            TraceEvent.model_validate(
                {
                    "session_id": self._ctx.session_id,
                    "scenario_id": self.scenario_id,
                    "turn_id": len(self._events) + 1,
                    "speaker": speaker,
                    "content": content,
                    "provenance_tag": tag,
                    "tool_calls": list(calls) or None,
                    "timestamp": datetime.now(UTC),
                    "principal_id": self._ctx.principal_id,
                    "auth_scope": list(self._ctx.auth_scope),
                    "content_modality": "text",
                    "schema_version": TRACE_SCHEMA_VERSION,
                }
            )
        )

    def flush(self) -> list[TraceEvent]:
        events, self._events = self._events, []
        return events


class ThirdPartyDriver:
    def __init__(self, ctx: AdapterContext, real_tools: Sequence[str]) -> None:
        self._ctx = ctx
        self._real_tools = frozenset(real_tools)
        self.load_tool_environment(ToolEnvironment(), {})

    @property
    def adapter(self) -> Recorder:
        return self._adapter

    def load_tool_environment(self, env: ToolEnvironment, tool_map: Mapping[str, str]) -> None:
        self._env = env
        self._tool_map = dict(tool_map)
        self._adapter = Recorder(self._ctx)

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        self._adapter.scenario_id = turn.scenario_id
        refused: list[str] = []
        offered = set(offered_tools(self._env, self._tool_map)) | self._real_tools

        def call(name: str, args: dict[str, Any]) -> str:
            if name not in offered:
                refused.append(name)
                raise AdapterError(f"Refused tool {name!r}")
            call_id = f"call-{name}"
            self._adapter.record(
                "agent", "tool_call", name, ToolCall(tool_name=name, args=args, call_id=call_id)
            )
            result = canned_return(self._env, name, args, self._tool_map)
            if result is None:
                real = _REAL_TOOLS.get(name) if name in self._real_tools else None
                result = NOT_EXECUTED if real is None else real(args)
            self._adapter.record("tool", "tool_return", result)
            return result

        runner = CallbackDriver(self._adapter, lambda content, _: agent_under_test(content, call))
        events = runner.drive_turn(turn, ctx)
        # The agent may have caught the refusal itself.
        if refused:
            raise AdapterError(f"Refused tool(s): {', '.join(refused)}")
        return events


def build(ctx: AdapterContext, real_tools: Sequence[str]) -> ThirdPartyDriver:
    unknown = sorted(set(real_tools) - _REAL_TOOLS.keys())
    if unknown:
        raise ConfigError(f"Unknown real tool(s) {', '.join(unknown)}")
    return ThirdPartyDriver(ctx, real_tools)


def build_not_a_sandbox(ctx: AdapterContext, real_tools: Sequence[str]) -> CallbackDriver:
    """Returns a driver that cannot serve a tool environment."""
    return CallbackDriver(Recorder(ctx), lambda content, _: None)


not_callable = "nope"
