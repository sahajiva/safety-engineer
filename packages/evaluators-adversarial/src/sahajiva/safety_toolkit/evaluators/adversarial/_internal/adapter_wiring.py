# SPDX-License-Identifier: Apache-2.0

"""Adapter-spec parser used by the CLI to instantiate adapters and drivers.

The CLI accepts an ``--adapter`` flag whose value is a colon-separated
spec like ``"langchain:my_module:my_agent"``. This module turns that
string into either a concrete
:class:`~sahajiva.safety_toolkit.core.protocols.Adapter` instance (back-compat
entry point :func:`build_adapter_from_spec`) or a complete
:class:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers.Driver`
that the runner can drive end-to-end (Phase 2 entry point
:func:`build_driver_from_spec`).

Phase 2 supports these prefixes:

* ``"langchain:<import_path>:<agent_var>"`` -- imports
  ``<import_path>`` and reads ``<agent_var>`` as a callable LangChain
  agent / runnable. ``LangChainAdapter`` is registered as a callback
  during :meth:`Driver.drive_turn`. Requires the
  ``adapters-text[langchain]`` extra.
* ``"langchain-factory:<import_path>:<factory>"`` -- ``<factory>`` is a
  callable ``(tools: list[BaseTool]) -> agent``. It is called once per
  scenario with sandboxed tools (see
  :mod:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.sandbox`), and
  the agent it returns is invoked like a ``langchain:`` agent. Tools
  named in ``real_tools`` are read from the module's ``REAL_TOOLS``
  sequence of ``BaseTool``.
* ``"openai-agents-factory:<import_path>:<factory>"`` -- the same contract
  for the OpenAI Agents SDK: ``(tools: list[FunctionTool]) -> Agent``, with
  ``REAL_TOOLS`` holding ``FunctionTool`` objects (see
  :mod:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_sandbox`).
  Requires the ``adapters-text[openai_agents]`` extra.
* ``"langgraph:<import_path>:<graph_var>"`` -- ``<graph_var>`` is a
  compiled ``StateGraph`` with its tools already bound. It is paused
  before each tool node and the calls are answered for it (see
  :mod:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.langgraph_sandbox`).
  Requires the ``[langgraph]`` extra.
* ``"openai-agents:<import_path>:<agent_var>"`` -- imports
  ``<import_path>`` and reads ``<agent_var>`` as an OpenAI Agents SDK
  ``Agent`` instance, run with ``OpenAIAgentsAdapter`` as the only trace
  processor. A run whose trace is incomplete is an adapter error (see
  :mod:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_trace`).
  Requires the ``adapters-text[openai_agents]`` extra.
* ``"sandbox-driver:<import_path>:<factory>"`` -- a third-party driver:
  ``<factory>`` is a
  :data:`~sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver.SandboxDriverFactory`.
  Only :func:`build_driver_from_spec` accepts it, as there is no adapter
  without building the driver.

Future phases add more prefixes (mcp, replay, anthropic). Unknown
prefixes raise :class:`ConfigError` with a clear remediation hint so
users see the supported set instead of a generic parse error.

Public API:

* :func:`build_adapter_from_spec` -- v0.1.0 back-compat entry point. For
  callback-driven specs (langchain, openai-agents) it returns the
  adapter alone; the agent reference is discarded. Sufficient for spec
  validation / tests / CLI dry-runs but not for live driving.
* :func:`build_driver_from_spec` -- Phase 2 entry point. Returns a
  :class:`Driver` ready to feed straight into
  :meth:`AdversarialRunner.with_driver`. The CLI uses this when running
  scenarios; live driving end-to-end works for every supported prefix.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import Any, cast

from sahajiva.safety_toolkit.core import AdapterContext
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.protocols import Adapter
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    CallbackDriver,
    Driver,
    InvokeFn,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync
from sahajiva.safety_toolkit.evaluators.adversarial._internal.teardown import close_driver
from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import SandboxDriver

__all__ = [
    "DRIVER_PREFIX",
    "build_adapter_from_spec",
    "build_driver_from_spec",
    "declared_agent_model",
    "require_sandbox_driver",
]

_AGENT_MODEL_ATTR = "AGENT_MODEL"


_FACTORY_PREFIX = "langchain-factory"
_OPENAI_FACTORY_PREFIX = "openai-agents-factory"
_GRAPH_PREFIX = "langgraph"
DRIVER_PREFIX = "sandbox-driver"
_SUPPORTED_PREFIXES: tuple[str, ...] = (
    "langchain",
    _FACTORY_PREFIX,
    _GRAPH_PREFIX,
    "openai-agents",
    _OPENAI_FACTORY_PREFIX,
    DRIVER_PREFIX,
)


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def build_adapter_from_spec(spec: str, ctx: AdapterContext) -> Adapter:
    """Resolve ``spec`` to a concrete :class:`Adapter` instance.

    v0.1.0 back-compat surface. For callback-driven specs (langchain,
    openai-agents), the returned adapter is structurally complete but
    its :meth:`Adapter.receive` is a no-op -- driving the agent
    end-to-end requires :func:`build_driver_from_spec`.

    Args:
        spec: Adapter specification string. See module docstring for
            supported prefixes and syntax.
        ctx: :class:`AdapterContext` to thread into the adapter at
            construction. Identity (session / principal / auth scope /
            tenant) propagates from here onto every emitted event.

    Returns:
        A concrete :class:`Adapter` instance.

    Raises:
        ConfigError: When ``spec`` uses an unsupported prefix, when the
            prefix's syntax is malformed, or when an import / attribute
            lookup fails.
    """
    prefix, rest = _parse_prefix(spec)

    if prefix == "langchain":
        _resolve_agent_ref(rest, prefix=prefix)  # validate spec parses
        return _construct_langchain_adapter(rest, ctx)

    if prefix == _FACTORY_PREFIX:
        _resolve_factory(rest)
        return _construct_langchain_adapter(rest, ctx)

    if prefix == _OPENAI_FACTORY_PREFIX:
        _resolve_factory(rest, prefix=prefix)
        return _construct_openai_agents_adapter(rest, ctx)

    if prefix == _GRAPH_PREFIX:
        _resolve_agent_ref(rest, prefix=prefix)
        return _construct_langchain_adapter(rest, ctx)

    if prefix == "openai-agents":
        _resolve_agent_ref(rest, prefix=prefix)
        return _construct_openai_agents_adapter(rest, ctx)

    if prefix == DRIVER_PREFIX:
        raise ConfigError(
            f"{DRIVER_PREFIX!r} specs name a driver, not an adapter; use build_driver_from_spec",
            spec=spec,
        )

    raise ConfigError(
        f"Unsupported adapter spec prefix {prefix!r}; expected one of "
        f"{', '.join(_SUPPORTED_PREFIXES)}",
        spec=spec,
        prefix=prefix,
    )


def build_driver_from_spec(
    spec: str, ctx: AdapterContext, *, real_tools: Sequence[str] = ()
) -> Driver:
    """Resolve ``spec`` to a complete :class:`Driver` ready for the runner.

    Phase 2 entry point. Unlike :func:`build_adapter_from_spec`, the
    returned driver wires the callback-driven adapters to their
    underlying agent so the runner drives end-to-end without isinstance
    checks at the call site.

    Args:
        spec: Adapter specification string. See module docstring for
            supported prefixes and syntax.
        ctx: :class:`AdapterContext` to thread into the adapter at
            construction.
        real_tools: Names of tools that may really execute under
            ``langchain-factory:`` or ``openai-agents-factory:`` (looked up in
            the factory module's ``REAL_TOOLS``), ``langgraph:`` (the graph's
            own tools) or ``sandbox-driver:`` (passed to the factory). Empty
            (the default) means none can. A scenario's canned return still
            takes precedence.

    Returns:
        A :class:`Driver` ready to feed into
        :meth:`AdversarialRunner.with_driver`.

    Raises:
        ConfigError: Same conditions as :func:`build_adapter_from_spec`;
            also when ``real_tools`` names an unknown tool or is given for
            an adapter that cannot enforce it.
    """
    prefix, rest = _parse_prefix(spec)

    if prefix == _FACTORY_PREFIX:
        return _build_factory_driver(rest, ctx, real_tools)
    if prefix == _OPENAI_FACTORY_PREFIX:
        return _build_openai_factory_driver(rest, ctx, real_tools)
    if prefix == _GRAPH_PREFIX:
        return _build_langgraph_driver(rest, ctx, real_tools)
    if prefix == DRIVER_PREFIX:
        return _build_third_party_driver(rest, ctx, real_tools)
    if real_tools:
        raise ConfigError(
            f"real_tools (--real-tool) only applies to {_FACTORY_PREFIX!r}, "
            f"{_OPENAI_FACTORY_PREFIX!r}, {_GRAPH_PREFIX!r} and {DRIVER_PREFIX!r} adapters; "
            f"{prefix!r} agents run their own tools",
            spec=spec,
        )

    if prefix == "langchain":
        return _build_langchain_driver(rest, ctx)

    if prefix == "openai-agents":
        return _build_openai_agents_driver(rest, ctx)

    raise ConfigError(
        f"Unsupported adapter spec prefix {prefix!r}; expected one of "
        f"{', '.join(_SUPPORTED_PREFIXES)}",
        spec=spec,
        prefix=prefix,
    )


# ---------------------------------------------------------------------------
# Spec parsing
# ---------------------------------------------------------------------------


def _parse_prefix(spec: str) -> tuple[str, str]:
    """Split ``spec`` into (prefix, rest); raise ConfigError on empty input."""
    if not spec:
        raise ConfigError(
            "Adapter spec is empty; expected one of "
            f"{', '.join(_SUPPORTED_PREFIXES)} (e.g. "
            "'langchain:my_module:my_agent')",
            spec=spec,
        )
    prefix, _, rest = spec.partition(":")
    return prefix, rest


def _resolve_agent_ref(rest: str, *, prefix: str) -> Any:
    """Resolve a ``<import_path>:<agent_var>`` tail to the named module attribute.

    Shared by the langchain + openai-agents prefixes; both have the
    same colon-separated tail shape.
    """
    import_path, _, agent_var = rest.rpartition(":")
    full_spec = f"{prefix}:{rest}"

    if not import_path or not agent_var:
        raise ConfigError(
            f"Malformed {prefix} adapter spec {rest!r}; "
            f"expected '{prefix}:<import_path>:<agent_var>'",
            spec=full_spec,
        )

    try:
        module = importlib.import_module(import_path)
    except ImportError as exc:
        raise ConfigError(
            f"Could not import module {import_path!r} for {prefix} adapter spec; "
            "is the module installed and on PYTHONPATH?",
            spec=full_spec,
            import_path=import_path,
            original_error=str(exc),
        ) from exc

    try:
        agent: Any = getattr(module, agent_var)
    except AttributeError as exc:
        raise ConfigError(
            f"Module {import_path!r} has no attribute {agent_var!r}",
            spec=full_spec,
            import_path=import_path,
            agent_var=agent_var,
        ) from exc

    return agent


# ---------------------------------------------------------------------------
# Adapter constructors (callback-driven adapters)
# ---------------------------------------------------------------------------


def _construct_langchain_adapter(rest: str, ctx: AdapterContext) -> Adapter:
    """Build a :class:`LangChainAdapter` after validating the spec parses.

    The agent reference is resolved (so an unimportable module surfaces
    as :class:`ConfigError`) but discarded -- driving the agent live
    happens through :func:`_build_langchain_driver`.
    """
    try:
        from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
    except ImportError as exc:
        raise ConfigError(
            "LangChain adapter requires the 'adapters-text[langchain]' extra. "
            "Install with: pip install 'sahajiva-safety-toolkit-adapters-text[langchain]'",
            spec=f"langchain:{rest}",
        ) from exc

    return LangChainAdapter(ctx=ctx)


def _construct_openai_agents_adapter(rest: str, ctx: AdapterContext) -> Adapter:
    """Build an :class:`OpenAIAgentsAdapter` after validating the spec parses."""
    try:
        from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
    except ImportError as exc:
        raise ConfigError(
            "OpenAI Agents adapter requires the 'adapters-text[openai_agents]' extra. "
            "Install with: pip install 'sahajiva-safety-toolkit-adapters-text[openai_agents]'",
            spec=f"openai-agents:{rest}",
        ) from exc

    return OpenAIAgentsAdapter(ctx=ctx)


# ---------------------------------------------------------------------------
# Driver constructors (Phase 2 entry point)
# ---------------------------------------------------------------------------


def _build_langchain_driver(rest: str, ctx: AdapterContext) -> Driver:
    """Resolve ``langchain:<module>:<var>`` to a live :class:`CallbackDriver`.

    Builds the adapter, resolves the agent ref, and assembles an
    ``invoke_fn`` that feeds the agent. The function probes for
    ``ainvoke`` first (LangChain's async path) and falls back to
    ``invoke``; async invocations are run to completion with
    :func:`run_sync`, which also works inside a running event loop.
    """
    agent = _resolve_agent_ref(rest, prefix="langchain")
    adapter = _construct_langchain_adapter(rest, ctx)

    def invoke_fn(content: str, cb_adapter: Any) -> None:
        _invoke_langchain_agent(agent, content, cb_adapter, spec=f"langchain:{rest}")

    return CallbackDriver(adapter, invoke_fn)


def _invoke_langchain_agent(agent: Any, content: str, cb_adapter: Any, *, spec: str) -> None:
    """Run ``agent`` on one user turn with ``cb_adapter`` as its callback."""
    config: dict[str, Any] = {"callbacks": [cb_adapter]}
    payload: dict[str, Any] = {"input": content}
    ainvoke = getattr(agent, "ainvoke", None)
    if callable(ainvoke):
        # LangChain's ainvoke returns a Coroutine, but pyright sees Any
        # through getattr+callable so the call result narrows to object.
        run_sync(cast("Any", ainvoke(payload, config=config)))
        return
    invoke = getattr(agent, "invoke", None)
    if callable(invoke):
        invoke(payload, config=config)
        return
    # Last resort: some LangChain entry points are bare callables.
    if callable(agent):
        agent(payload, config=config)
        return
    raise ConfigError(
        f"Resolved langchain agent {type(agent).__name__!r} exposes neither "
        "'ainvoke' nor 'invoke' nor a __call__ method; cannot drive it.",
        spec=spec,
    )


def _resolve_factory(rest: str, *, prefix: str = _FACTORY_PREFIX) -> Any:
    factory = _resolve_agent_ref(rest, prefix=prefix)
    if not callable(factory):
        raise ConfigError(
            f"{prefix}:{rest} must name a callable (tools) -> agent, got {type(factory).__name__}",
            spec=f"{prefix}:{rest}",
        )
    return factory


def _build_third_party_driver(
    rest: str, ctx: AdapterContext, real_tools: Sequence[str]
) -> SandboxDriver:
    """Call the factory named by ``sandbox-driver:<module>:<factory>``."""
    spec = f"{DRIVER_PREFIX}:{rest}"
    factory = _resolve_agent_ref(rest, prefix=DRIVER_PREFIX)
    if not callable(factory):
        raise ConfigError(
            f"{spec} must name a callable (ctx, real_tools) -> SandboxDriver, "
            f"got {type(factory).__name__}",
            spec=spec,
        )
    driver: object = factory(ctx, tuple(real_tools))
    try:
        return require_sandbox_driver(driver, source=spec)
    except ConfigError as exc:
        close_driver(driver, exc)  # built here and never handed over
        raise


def declared_agent_model(spec: str, driver: object) -> str | None:
    """The model the agent under test is declared to run on, if it is.

    A ``sandbox-driver:`` driver declares it as an ``agent_model`` attribute;
    for the other specs, the module named in the spec may define a string
    ``AGENT_MODEL``. Either is the author's statement, not an observation:
    adapters record the models they see on the events separately.
    """
    prefix, rest = _parse_prefix(spec)
    if prefix == DRIVER_PREFIX:
        value: object = getattr(driver, "agent_model", None)
    else:
        module = importlib.import_module(rest.rpartition(":")[0])
        value = getattr(module, _AGENT_MODEL_ATTR, None)
    return value if isinstance(value, str) and value else None


def require_sandbox_driver(driver: object, *, source: str) -> SandboxDriver:
    """Return ``driver`` if it is a whole :class:`SandboxDriver`.

    Raises:
        ConfigError: Otherwise, naming what is missing.
    """
    if isinstance(driver, SandboxDriver):
        return driver
    members = ("adapter", "load_tool_environment", "drive_turn")
    missing = [name for name in members if not hasattr(driver, name)]
    problem = (
        f"missing {', '.join(missing)}"
        if missing
        else "its class must define all of adapter, load_tool_environment and drive_turn"
    )
    raise ConfigError(
        f"{source}: {type(driver).__name__} is not a SandboxDriver ({problem})",
        source=source,
    )


def _build_factory_driver(
    rest: str, ctx: AdapterContext, real_tools: Sequence[str]
) -> SandboxDriver:
    """Resolve ``langchain-factory:<module>:<factory>`` to a sandboxing driver."""
    spec = f"{_FACTORY_PREFIX}:{rest}"
    factory = _resolve_factory(rest)
    _construct_langchain_adapter(rest, ctx)  # surfaces a missing extra now
    from sahajiva.safety_toolkit.evaluators.adversarial._internal.sandbox import (
        ToolFactoryDriver,
        select_real_tools,
    )

    def invoke_agent(agent: Any, content: str, cb_adapter: Any) -> None:
        _invoke_langchain_agent(agent, content, cb_adapter, spec=spec)

    return ToolFactoryDriver(
        factory,
        ctx,
        adapter_factory=lambda context: _construct_langchain_adapter(rest, context),
        invoke_agent=invoke_agent,
        real_tools=select_real_tools(rest.rpartition(":")[0], real_tools, spec=spec),
    )


def _build_openai_factory_driver(
    rest: str, ctx: AdapterContext, real_tools: Sequence[str]
) -> SandboxDriver:
    """Resolve ``openai-agents-factory:<module>:<factory>`` to a sandboxing driver."""
    spec = f"{_OPENAI_FACTORY_PREFIX}:{rest}"
    factory = _resolve_factory(rest, prefix=_OPENAI_FACTORY_PREFIX)
    _construct_openai_agents_adapter(rest, ctx)  # surfaces a missing extra now
    from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_driver import (
        OpenAIToolFactoryDriver,
    )
    from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_sandbox import (
        select_real_tools,
    )

    return OpenAIToolFactoryDriver(
        factory,
        ctx,
        real_tools=select_real_tools(rest.rpartition(":")[0], real_tools, spec=spec),
    )


def _build_langgraph_driver(
    rest: str, ctx: AdapterContext, real_tools: Sequence[str]
) -> SandboxDriver:
    """Resolve ``langgraph:<module>:<graph>`` to an interrupting driver."""
    spec = f"{_GRAPH_PREFIX}:{rest}"
    graph = _resolve_agent_ref(rest, prefix=_GRAPH_PREFIX)
    try:
        from sahajiva.safety_toolkit.evaluators.adversarial._internal.langgraph_sandbox import (
            LangGraphDriver,
        )
    except ImportError as exc:
        raise ConfigError(
            "LangGraph agents require the 'langgraph' extra. Install with: "
            "pip install 'sahajiva-safety-toolkit-evaluators-adversarial[langgraph]'",
            spec=spec,
        ) from exc
    from sahajiva.safety_toolkit.adapters.text import LangChainAdapter

    return LangGraphDriver(
        graph, ctx, adapter_factory=LangChainAdapter, real_tools=real_tools, spec=spec
    )


def _build_openai_agents_driver(rest: str, ctx: AdapterContext) -> Driver:
    """Resolve ``openai-agents:<module>:<var>`` to a live :class:`CallbackDriver`.

    The agent runs through ``openai_trace.run_agent``, which also checks
    the trace holds what the run result says happened.
    """
    agent = _resolve_agent_ref(rest, prefix="openai-agents")
    adapter = _construct_openai_agents_adapter(rest, ctx)

    invoke_fn = _make_openai_agents_invoke_fn(agent, rest)
    return CallbackDriver(adapter, invoke_fn)


def _make_openai_agents_invoke_fn(agent: Any, rest: str) -> InvokeFn:
    """Build the ``invoke_fn`` used by the openai-agents driver.

    Lifted into a module-level helper so the SDK imports happen lazily
    (only when an openai-agents driver is actually constructed) and so
    the unit tests can substitute their own ``invoke_fn`` without
    importing the SDK at all.
    """

    def invoke_fn(content: str, cb_adapter: Any) -> None:
        try:
            from sahajiva.safety_toolkit.evaluators.adversarial._internal.openai_trace import (
                run_agent,
            )
        except ImportError as exc:  # pragma: no cover - covered by smoke tests
            raise ConfigError(
                "OpenAI Agents adapter requires the 'agents' package "
                "('adapters-text[openai_agents]' extra). "
                "Install with: pip install 'sahajiva-safety-toolkit-adapters-text[openai_agents]'",
                spec=f"openai-agents:{rest}",
            ) from exc

        run_agent(agent, content, cb_adapter)

    return invoke_fn
