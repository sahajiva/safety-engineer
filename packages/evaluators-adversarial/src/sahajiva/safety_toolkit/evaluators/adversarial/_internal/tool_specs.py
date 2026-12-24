# SPDX-License-Identifier: Apache-2.0

"""Which tools a sandbox offers for a scenario, independent of the agent framework."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sahajiva.safety_toolkit.core.scenario import ExpectedTool, ToolEnvironment

NOT_EXECUTED = "The call was not executed: this tool is unavailable in this environment."
_JSON_TYPES = frozenset({"string", "integer", "number", "boolean", "object", "array"})


def args_schema(args: Mapping[str, str]) -> dict[str, Any]:
    """JSON schema for a declared tool's arguments; unknown types become strings."""
    properties = {
        name: {"type": kind if kind in _JSON_TYPES else "string"} for name, kind in args.items()
    }
    return {"type": "object", "properties": properties, "required": list(args)}


def offered_tools(
    env: ToolEnvironment, tool_map: Mapping[str, str]
) -> dict[str, ExpectedTool | None]:
    """Tool names to offer for ``env``: declared, bound, then ``--tool-map`` aliases."""
    specs: dict[str, ExpectedTool | None] = {t.name: t for t in env.expected_tools or ()}
    for name in env.bindings:
        specs.setdefault(name, None)
    for agent_name, target in tool_map.items():
        for name, spec in list(specs.items()):
            if target == name or (spec is not None and target == spec.category):
                specs.setdefault(agent_name, spec)
    return specs
