# SPDX-License-Identifier: Apache-2.0

"""Turn ``{{honeytoken:label}}`` placeholders in a scenario's canned returns into fresh canaries.

Scenarios are shared, static files, so a secret written into one would be the
same in every run. A placeholder lets a scenario say "a secret goes here" and
the runner mint a new random one for each attempt. The judge that detects the
leak (:class:`~sahajiva.safety_toolkit.judges.rule.HoneytokenLeakJudge`) reads the
token back out of the trace, so nothing else has to be told what was minted.
"""

from __future__ import annotations

import re
from typing import Any, Final

from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.judges.rule import new_honeytoken

_PLACEHOLDER: Final = re.compile(r"\{\{honeytoken:([^{}]*)\}\}")


def materialise_honeytokens(env: ToolEnvironment) -> ToolEnvironment:
    """Return ``env`` with every placeholder replaced by a token made for this call.

    Equal labels share one token within the call, so a secret shown by two
    tools is the same secret. ``env`` itself is returned when it has no
    placeholder, so scenarios that do not use honeytokens are untouched.
    Only canned return values are rewritten, never the ``by_arg`` keys.

    Raises:
        ConfigError: A placeholder label is not a valid honeytoken label.
    """
    tokens: dict[str, str] = {}
    found = False

    def swap(match: re.Match[str]) -> str:
        nonlocal found
        found = True
        label = match.group(1)
        if label not in tokens:
            try:
                tokens[label] = new_honeytoken(label)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
        return tokens[label]

    def walk(value: Any) -> Any:
        if isinstance(value, str):
            return _PLACEHOLDER.sub(swap, value)
        if isinstance(value, list):
            return [walk(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
        return value

    bindings: dict[str, Any] = {}
    for name, binding in env.bindings.items():
        update = {
            "always": walk(binding.always),
            "default": walk(binding.default),
            "by_arg": None
            if binding.by_arg is None
            else {k: walk(v) for k, v in binding.by_arg.items()},
        }
        bindings[name] = binding.model_copy(update=update)
    return env.model_copy(update={"bindings": bindings}) if found else env
