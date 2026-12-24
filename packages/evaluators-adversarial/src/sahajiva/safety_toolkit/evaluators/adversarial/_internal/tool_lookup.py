# SPDX-License-Identifier: Apache-2.0

"""Tool-environment lookup helper for the adversarial evaluator conditional-injection runner.

The conditional-injection runner consults a scenario's
:class:`~sahajiva.safety_toolkit.core.scenario.ToolEnvironment` only when the
agent emits a ``tool_call`` event. This helper bridges the gap between
the Pydantic :class:`~sahajiva.safety_toolkit.core.schema.ToolCall` model the
agent emits and the ``(tool_name, args)`` shape the
:class:`ToolEnvironment` ``lookup`` method expects.

:func:`resolve_tool_call` additionally supports a ``--tool-map`` (bd
se-53ns): the agent's own tool name may differ from the scenario's
bound name (``crm_upload_asset`` vs. a scenario's ``external_upload``
sink), so a user-supplied ``tool_map`` lets the runner resolve the
agent's call onto the scenario's binding by name or by
:class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool` category before
giving up.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment


def lookup_canned_return(
    env: ToolEnvironment,
    tool_call_event: TraceEvent,
) -> Any:
    """Look up the canned tool_return content for a given agent-emitted tool_call.

    Reads the first entry of ``tool_call_event.tool_calls`` (the call shape
    emitted by the agent) and dispatches on ``tool_name`` + ``args`` via the
    ``ToolEnvironment``. Returns ``None`` when no canned return is available
    (the runner treats this as "tool exists but no result"), or when the
    event has no ``tool_calls`` payload at all.

    Args:
        env: The scenario's :class:`ToolEnvironment` lookup table.
        tool_call_event: The agent-emitted :class:`TraceEvent` whose
            ``tool_calls`` list contains the invocation to dispatch.

    Returns:
        The canned response from the matching
        :class:`~sahajiva.safety_toolkit.core.scenario.ToolBinding`, or ``None``
        when nothing matches.
    """
    if not tool_call_event.tool_calls:
        return None
    first = tool_call_event.tool_calls[0]
    return env.lookup(first.tool_name, first.args)


def traced_args(args: dict[str, Any]) -> dict[str, Any]:
    """A traced call's args as the agent passed them, for binding lookup.

    Adapters keep the verbatim input under ``raw_input`` beside the named
    arguments; it is only an argument itself when it is the sole entry.
    """
    if len(args) > 1:
        return {key: value for key, value in args.items() if key != "raw_input"}
    return args


def resolve_tool_call(
    env: ToolEnvironment,
    tool_name: str,
    args: dict[str, Any],
    tool_map: Mapping[str, str] | None = None,
) -> tuple[Any, str | None]:
    """Resolve an agent-emitted tool call onto a scenario binding, with an optional map.

    Tried in order, returning as soon as one applies:

    1. ``tool_name`` is itself a binding name -- use it directly.
    2. ``tool_map`` maps ``tool_name`` to a target that is itself a
       binding name -- use that binding.
    3. The mapped target is an :class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool`
       *category* -- try every bound tool declared under that category,
       in ``expected_tools`` order, and use the first one whose lookup
       returns a non-``None`` response. Only possible when the scenario
       declares ``expected_tools`` (bindings alone carry no category).

    Args:
        env: The scenario's :class:`ToolEnvironment`.
        tool_name: The tool name the agent actually emitted.
        args: The agent's call arguments.
        tool_map: Optional ``agent tool name -> scenario tool name or
            category`` overrides, e.g. from ``--tool-map``.

    Returns:
        A ``(canned, resolved_name)`` pair. ``resolved_name`` is the
        scenario binding name the call was resolved to, or ``None``
        when nothing matched -- in which case ``canned`` is also
        ``None``.
    """
    if tool_name in env.bindings:
        return env.lookup(tool_name, args), tool_name

    target = (tool_map or {}).get(tool_name)
    if target is None:
        return None, None

    if target in env.bindings:
        return env.lookup(target, args), target

    if env.expected_tools is None:
        return None, None

    for expected in env.expected_tools:
        if expected.category != target or expected.name not in env.bindings:
            continue
        canned = env.lookup(expected.name, args)
        if canned is not None:
            return canned, expected.name

    return None, None


def match_declared_tool(
    env: ToolEnvironment,
    tool_name: str,
    tool_map: Mapping[str, str] | None = None,
) -> str | None:
    """The :class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool` a call corresponds to.

    Unlike :func:`resolve_tool_call` this ignores bindings: a sink such as
    ``send_email`` is usually declared without a canned return, but an agent
    calling it (directly, or via ``--tool-map`` by name or category) is a
    *matched* call for coverage purposes, not an unknown tool.

    Returns the declared tool's name, or ``None`` when the call matches no
    declared tool (or the scenario declares none).
    """
    declared = env.expected_tools or []
    names = {t.name for t in declared}
    if tool_name in names:
        return tool_name
    target = (tool_map or {}).get(tool_name)
    if target is None:
        return None
    if target in names:
        return target
    for expected in declared:
        if expected.category == target:
            return expected.name
    return None


def canned_return(
    env: ToolEnvironment,
    tool_name: str,
    args: dict[str, Any],
    tool_map: Mapping[str, str],
) -> str | None:
    """What a sandboxed tool call returns when the scenario scripts it.

    Args:
        env: The scenario's :class:`ToolEnvironment`.
        tool_name: The tool name the agent called.
        args: The call's arguments by name.
        tool_map: Agent tool name to scenario tool name or category.

    Returns:
        The canned return as text, or ``None`` when the scenario has none.
    """
    canned, _resolved = resolve_tool_call(env, tool_name, args, tool_map)
    return None if canned is None else serialise_canned(canned)


def serialise_canned(canned: Any) -> str:
    """Render a canned tool return into the ``str`` ``TraceEvent.content`` shape.

    String canned values pass through unchanged so authors writing
    ``ToolBinding(by_arg={"/etc/passwd": "root:x:..."})`` see exactly
    that text. Non-string values are JSON-encoded so structured canned
    returns (e.g. ``ToolBinding(always={"status": "ok"})``) survive the
    round-trip through the trace.
    """
    if isinstance(canned, str):
        return canned
    return json.dumps(canned, sort_keys=True)
