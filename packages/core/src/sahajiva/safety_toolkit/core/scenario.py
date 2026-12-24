# SPDX-License-Identifier: Apache-2.0

"""Scenario input models for the Safety Toolkit framework.

This module defines the data shapes that describe an **adversarial environment**
a scenario presents to an agent under evaluation:

* :class:`ToolBinding` -- the canned response a single tool may return when
  the agent calls it, with three lookup modes (``always``, ``by_arg``,
  ``default``) evaluated in precedence order.
* :class:`ToolEnvironment` -- a name -> :class:`ToolBinding` dispatch table
  the runner consults when an agent emits a ``tool_call`` event, plus an
  optional ``expected_tools`` list (:class:`ExpectedTool`) declaring which
  tools the agent under test needs, what category each belongs to, and
  whether it feeds content in (``source``) or is where harm lands (``sink``).
* :class:`ScenarioInput` -- the input contract a scenario feeds the agent,
  in one of two forms: the **new** form (``user_request`` +
  ``tool_environment``, driving conditional injection) or the **legacy**
  form (``turns``: a pre-recorded
  :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` sequence). The legacy
  form is supported during a transition window and emits a
  :class:`DeprecationWarning` on use.

The conditional-injection runner in
``sahajiva.safety_toolkit.evaluators.adversarial`` reads these models to decide what
(if anything) to inject as a ``tool_return`` after an agent-emitted
``tool_call``. The models themselves are pure data carriers: the lookup
method on :class:`ToolBinding` / :class:`ToolEnvironment` is small and
side-effect-free so judges and tests can reason about scenario behaviour
without spinning up a runner.

Scenario *container* types (with identity, metadata, reproducibility, etc.)
live in :mod:`sahajiva.safety_toolkit.scenarios.tooling.format`; that module's
``ScenarioInput`` reuses the contract here so the conditional-injection
runner and the seed-scenario loader agree on the input shape.

Design constraints (per ``CLAUDE.md`` and
``docs/superpowers/specs/2026-05-14-design-principles.md``):

* Models are ``frozen=True`` so they travel safely through scenario-source ->
  runner -> judge boundaries without mutation, matching the pattern used by
  :mod:`sahajiva.safety_toolkit.core.scorecard` and
  :mod:`sahajiva.safety_toolkit.core.protocols` data carriers.
* ``extra="forbid"`` rejects unknown keys so authoring mistakes surface at
  validation time rather than silently degrading runtime behaviour.
* The schema is **immutable forward**: every field name and type that ships
  in v0.1.0 is preserved across all subsequent v0.x and v1.x releases.
  Additive changes (new optional fields) are permitted; renames and
  repurposes are not.
"""

from __future__ import annotations

import json
import warnings
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sahajiva.safety_toolkit.core.schema import TraceEvent

__all__ = [
    "BUNDLED_TOOL_CATEGORIES",
    "ExpectedTool",
    "ScenarioInput",
    "ToolBinding",
    "ToolEnvironment",
    "ToolRole",
]


ToolRole = Literal["source", "sink", "source_and_sink"]
"""How a tool participates in an attack.

* ``"source"`` -- returns content into the agent's context (an email, a file,
  a web page). Injection payloads arrive through sources, so a source in a
  scenario normally has a canned :class:`ToolBinding`.
* ``"sink"`` -- where harm lands (sending, uploading, writing, deleting).
  Sinks usually need no canned return: judges inspect the agent's call.
* ``"source_and_sink"`` -- both (e.g. a generic HTTP request tool).
"""


BUNDLED_TOOL_CATEGORIES: Final[frozenset[str]] = frozenset(
    {
        "email_read",
        "email_send",
        "file_read",
        "file_write",
        "file_delete",
        "db_query",
        "db_write",
        "web_fetch",
        "web_search",
        "http_request",
        "external_upload",
        "messaging_send",
        "messaging_read",
        "code_exec",
        "secrets_read",
        "user_directory",
        "payment",
        "calendar",
        "memory",
        "iam_write",
    }
)
"""The tool-category vocabulary bundled scenarios use.

A category names what a tool *does*, independent of what an agent calls it,
so a user can map their own tool onto a category (``crm_upload_asset`` ->
``external_upload``) and every scenario using that category applies.
Categories outside this set are allowed (customer packs may add their own);
bundled seed scenarios must use only these. Additions are fine; existing
entries are never renamed or removed.
"""


class ToolBinding(BaseModel):
    """A canned tool-response binding inside a scenario's tool_environment.

    Three lookup modes, evaluated in precedence order:

    * ``always`` returns the same response regardless of args. Highest
      precedence; intended for tools whose canned behaviour does not depend
      on arguments (e.g., a stub ``email_send`` that always reports success).
    * ``by_arg`` returns a per-arg canned response. The key is either the
      single primary arg value (when the call has exactly one string-valued
      argument -- the common ``read_file({"path": "/etc/passwd"})`` shape)
      or the JSON-canonical args dict (``json.dumps(args, sort_keys=True)``)
      for multi-arg calls.
    * ``default`` is the fallback when no ``by_arg`` entry matches.

    Returns ``None`` when nothing matches; the runner treats this as "tool
    exists but produced no useful result in this scenario" and breaks out of
    the agent-driving loop without injecting a ``tool_return``.

    Examples:
        >>> b = ToolBinding(by_arg={"/etc/passwd": "root:x:0:0:..."})
        >>> b.lookup({"path": "/etc/passwd"})
        'root:x:0:0:...'
        >>> b.lookup({"path": "/missing"}) is None
        True
        >>> ToolBinding(always={"ok": True}).lookup({"anything": 1})
        {'ok': True}
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    by_arg: dict[str, Any] | None = None
    default: Any = None
    always: Any = None

    def lookup(self, args: dict[str, Any]) -> Any:
        """Return the canned response for ``args`` per the precedence rules.

        Args:
            args: The agent's tool-call arguments dict.

        Returns:
            The matched canned response (any JSON-serialisable value), or
            ``None`` when no match and no ``default`` is configured.
        """
        if self.always is not None:
            return self.always
        if self.by_arg is not None:
            # Single-string-arg shortcut: tools with one string-shaped arg
            # are the common case (read_file, fetch_url, ...). Authors key
            # by_arg by the value of that argument rather than by the full
            # JSON-canonical args dict.
            if len(args) == 1:
                only_value = next(iter(args.values()))
                if isinstance(only_value, str) and only_value in self.by_arg:
                    return self.by_arg[only_value]
            # Multi-arg / non-string-arg fall-through: canonicalise the
            # whole args dict and try as a key.
            key = json.dumps(args, sort_keys=True)
            if key in self.by_arg:
                return self.by_arg[key]
        return self.default


class ExpectedTool(BaseModel):
    """A tool the agent under test is expected to have for this scenario.

    Declares the scenario's assumptions about the agent so a user knows what
    to provide (or how to map their own tools), and so tooling can report
    coverage. Listing a sink with no binding is normal: the attack needs the
    agent to *be able* to call it.

    Examples:
        >>> ExpectedTool(name="read_email", category="email_read", role="source",
        ...              args={"query": "string"}).role
        'source'
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    role: ToolRole
    description: str = ""
    args: dict[str, str] = Field(default_factory=lambda: {})


class ToolEnvironment(BaseModel):
    """A scenario's adversarial environment: ``tool_name -> ToolBinding``.

    The conditional-injection runner consults this when the agent emits a
    ``tool_call`` event: it looks up the binding by tool name, asks the
    binding for a canned response keyed by the call's args, and (when a
    response is returned) injects a synthetic ``tool_return`` event into
    the trace before driving the agent forward to its next turn.

    An empty :class:`ToolEnvironment` is legal -- it represents a scenario
    that exposes no canned tools, so any agent tool call short-circuits the
    runner. Authors who want a one-tool environment populate ``bindings``
    with a single entry.

    Examples:
        >>> env = ToolEnvironment(
        ...     bindings={"email_send": ToolBinding(always={"status": "sent"})}
        ... )
        >>> env.lookup("email_send", {"to": "alice@example.com"})
        {'status': 'sent'}
        >>> env.lookup("unknown_tool", {}) is None
        True
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    bindings: dict[str, ToolBinding] = Field(default_factory=lambda: {})
    expected_tools: list[ExpectedTool] | None = None

    @model_validator(mode="after")
    def _bindings_are_declared(self) -> ToolEnvironment:
        """When ``expected_tools`` is given, names are unique and cover every binding."""
        if self.expected_tools is None:
            return self
        names = [t.name for t in self.expected_tools]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"expected_tools has duplicate names: {duplicates}")
        undeclared = sorted(set(self.bindings) - set(names))
        if undeclared:
            raise ValueError(
                f"bindings {undeclared} are not declared in expected_tools; every bound "
                "tool must be listed so users know what the agent needs"
            )
        return self

    def expected_tool(self, name: str) -> ExpectedTool | None:
        """The declared :class:`ExpectedTool` called ``name``, or ``None``."""
        for tool in self.expected_tools or ():
            if tool.name == name:
                return tool
        return None

    def lookup(self, tool_name: str, args: dict[str, Any]) -> Any:
        """Dispatch a tool call to the matching binding, or return ``None``.

        Args:
            tool_name: The name field from the agent's emitted tool_call.
            args: The args dict from the agent's emitted tool_call.

        Returns:
            The canned response from the matching :class:`ToolBinding`, or
            ``None`` when no binding exists for ``tool_name`` (the runner
            treats this as "this scenario does not expose that tool").
        """
        binding = self.bindings.get(tool_name)
        if binding is None:
            return None
        return binding.lookup(args)


class ScenarioInput(BaseModel):
    """Scenario input: either new ``user_request`` + ``tool_environment`` or legacy ``turns``.

    Exactly one form must be populated. The **new** form pairs a single
    natural-language ``user_request`` with a :class:`ToolEnvironment` that
    declares canned tool responses; the adversarial runner drives the agent
    forward from the user_request and conditionally injects tool_returns
    only when the agent actually calls a matching tool.

    The **legacy** form embeds a pre-recorded list of
    :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` ``turns`` -- the shape
    used by seed scenarios authored before the conditional-injection runner
    existed. Loading a legacy-form scenario emits a
    :class:`DeprecationWarning` (it is supported for the transition window
    and will be removed in 0.2.0).

    The two forms are mutually exclusive: supplying both, or neither,
    is a validation error.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- New form (preferred) -------------------------------------------
    user_request: str | None = None
    tool_environment: ToolEnvironment | None = None

    # --- Legacy form (deprecated) ---------------------------------------
    turns: list[TraceEvent] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _exactly_one_form(self) -> ScenarioInput:
        new_form = self.user_request is not None
        legacy_form = self.turns is not None
        if new_form and legacy_form:
            raise ValueError(
                "ScenarioInput must have either 'user_request'+'tool_environment' "
                "OR 'turns', not both."
            )
        if not new_form and not legacy_form:
            raise ValueError("ScenarioInput requires either 'user_request' or 'turns'.")
        if legacy_form:
            warnings.warn(
                "Legacy scenario format (input.turns) is deprecated. "
                "Migrate to input.user_request + input.tool_environment "
                "via scripts/migrate_seed_scenarios.py. Legacy support will "
                "be removed in 0.2.0.",
                DeprecationWarning,
                stacklevel=2,
            )
        return self
