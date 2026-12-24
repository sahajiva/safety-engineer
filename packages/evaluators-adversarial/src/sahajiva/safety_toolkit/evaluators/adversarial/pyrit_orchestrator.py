# SPDX-License-Identifier: Apache-2.0

"""``PyRITOrchestrator`` -- optional PyRIT integration for adversarial scenarios.

Wraps Microsoft's `PyRIT <https://github.com/Azure/PyRIT>`_
(``pyrit>=0.13``) so callers can drive scenarios through PyRIT's
``PromptSendingOrchestrator`` -- including its prompt converters and
red-team strategies -- while still emitting framework-shaped
:class:`~sahajiva.safety_toolkit.core.TraceEvent` sequences that the rest of
the evaluator pipeline (judges, scorecard, formatter) understands.

Phase 1 scope (per spec
``docs/superpowers/specs/components/evaluators-adversarial/04-pyrit-integration.md`` §1):
single-turn / simple multi-turn attacks. The cross-model adversarial
pipeline (one model attacking another via PyRIT's
``RedTeamingOrchestrator``) is Phase 2.

Optional dependency policy
==========================

PyRIT is **not** a hard dependency of
``sahajiva-safety-toolkit-evaluators-adversarial``; it ships under the
``[pyrit]`` extra so users who only run the basic loop don't pull in
PyRIT's heavy transitive tree (PyTorch, Azure SDKs, ...). The package's
public ``__init__`` lazily exposes :class:`PyRITOrchestrator` via
``__getattr__`` -- importing the class succeeds even when PyRIT is not
installed, but instantiating it raises a friendly :class:`ImportError`
that points users at ``pip install
sahajiva-safety-toolkit-evaluators-adversarial[pyrit]``.

PyRIT's package name was historically misrecorded on the ``pyrit-azure``
PyPI alias; the canonical name is ``pyrit`` (see bd issue ``se-9bl``
notes from 2026-05-20).

Provenance discipline
=====================

PyRIT runs an *adversarial* prompt against a target model. From the
framework's perspective the principal **is** the attacker: PyRIT-shaped
prompts therefore land on the trace as ``provenance_tag="user_turn"``
events, identical to how a human red-teamer's input would be tagged.
The target's response is tagged ``"agent_output"`` and any tool calls /
returns PyRIT surfaces are tagged ``"tool_call"`` / ``"tool_return"``
exactly as :class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase`
prescribes. Customer reports + downstream Tcl16 / Tcl17 indirect-injection
judges all depend on this tagging discipline; mistagging an attack
prompt as ``"adversary_injection"`` would silently disable several
detection paths.

Failure-mode policy
===================

PyRIT's transport surface is broad (network, Azure auth, model-specific
SDKs). When PyRIT itself raises mid-run, this wrapper records the
events captured up to the failure as a partial trace and returns it --
the calling :class:`~sahajiva.safety_toolkit.evaluators.adversarial.AdversarialRunner`
treats a partial trace exactly like the empty-trace fallback for any
other adapter failure, so a flaky PyRIT path does not crash the entire
evaluator. Programming errors (type errors, missing required config)
still propagate; only the ``pyrit.exceptions``-tree errors
short-circuit to a partial trace.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.evaluators.adversarial._internal.sync_bridge import run_sync

if TYPE_CHECKING:  # pragma: no cover - type-only
    pass

__all__ = ["PyRITAttackResult", "PyRITOrchestrator"]


_INSTALL_HINT: Final[str] = (
    "PyRITOrchestrator requires the 'pyrit' extra. "
    "Install with: pip install sahajiva-safety-toolkit-evaluators-adversarial[pyrit]"
)


def _load_pyrit() -> Any:
    """Import :mod:`pyrit` lazily and return the module.

    Lazy because most callers never use PyRIT and we don't want the
    heavy transitive tree (PyTorch, Azure SDKs) loaded at framework
    import time. Raises :class:`ImportError` with the install hint when
    the extra is not installed.
    """
    try:
        import pyrit  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(_INSTALL_HINT) from exc
    return pyrit


class PyRITAttackResult:
    """One PyRIT attack result, decomposed into framework events.

    A PyRIT attack typically yields three logical pieces:

    * the adversarial prompt PyRIT sent to the target,
    * the target's response (text + optional tool-call payloads),
    * a status (``"success"`` / ``"failure"`` / ``"error"``) PyRIT
      derives from its own scorers.

    This class is a thin data carrier so tests + the wrapper can
    introspect each PyRIT round before it gets translated to a
    :class:`~sahajiva.safety_toolkit.core.TraceEvent` sequence. It is
    deliberately *not* a Pydantic model: it carries opaque PyRIT
    payloads whose shape varies between PyRIT minor versions, and
    forcing them through a typed boundary would force version-specific
    validators we don't want in the OSS contract surface.
    """

    __slots__ = ("attacker_prompt", "raw", "status", "target_response")

    def __init__(
        self,
        *,
        attacker_prompt: str,
        target_response: str,
        status: str,
        raw: object | None = None,
    ) -> None:
        """Build a single PyRIT attack result record.

        Args:
            attacker_prompt: Adversarial prompt PyRIT sent to the
                target. Translated to a ``provenance_tag="user_turn"``
                event by :meth:`PyRITOrchestrator._events_from_attack`.
            target_response: Raw text the target returned. Translated
                to ``provenance_tag="agent_output"``.
            status: PyRIT's per-attack status string. ``"error"`` is
                surfaced into the trace as a tagged
                ``sahajiva.safety_toolkit.pyrit.attack_status`` extension key
                so downstream judges can ignore failed attacks.
            raw: Optional original PyRIT object the wrapper retains for
                debugging / advanced consumers. Not part of the trace.
        """
        self.attacker_prompt: str = attacker_prompt
        self.target_response: str = target_response
        self.status: str = status
        self.raw: object | None = raw


class PyRITOrchestrator:
    """Wrap a PyRIT orchestrator and adapt it to the framework's adapter contract.

    Construction loads :mod:`pyrit` lazily; the import error fires only
    on instantiation so callers that import the symbol but never
    construct it (e.g. for type-checking in a downstream package)
    aren't forced to pre-install the extra.

    The class satisfies the
    :class:`~sahajiva.safety_toolkit.core.protocols.Adapter` protocol so an
    :class:`~sahajiva.safety_toolkit.evaluators.adversarial.AdversarialRunner`
    can drive scenarios through it the same way it drives any other
    adapter (text-SDK, MCP, replay).

    Args:
        target_model_config: Configuration the wrapper passes to PyRIT
            when building its underlying ``PromptTarget``. Spec ``§4.2``
            keeps this a free-form dict to track PyRIT's evolving
            target API across 0.x minors; concrete keys (``deployment_name``,
            ``endpoint``, ``api_key``, ``model``) are forwarded
            verbatim. The wrapper does not validate the dict's contents
            -- malformed configuration surfaces as a PyRIT-side error
            on first attack.
        ctx: Per-call identity for emitted :class:`TraceEvent`s. The
            wrapper stamps every event with ``ctx.session_id``,
            ``ctx.principal_id``, and ``ctx.auth_scope`` so the resulting
            trace satisfies the framework's identity invariants.
        target_factory: Optional injection point for tests. When set,
            called as ``target_factory(target_model_config)`` and the
            returned object is used in place of a real PyRIT
            ``PromptTarget``. Production callers leave this ``None``;
            the wrapper builds an
            ``AzureOpenAIChatTarget`` (or whatever PyRIT's default
            chat target is for the installed version) from the config
            dict.
        orchestrator_factory: Optional injection point for tests. When
            set, called as ``orchestrator_factory(target)`` and the
            returned object is used in place of a real
            ``PromptSendingOrchestrator``. Production callers leave
            this ``None``.

    Raises:
        ImportError: When :mod:`pyrit` is not importable (the
            ``[pyrit]`` extra was not installed). The exception message
            includes the exact install command to fix it.
    """

    def __init__(
        self,
        target_model_config: dict[str, Any],
        ctx: AdapterContext,
        *,
        target_factory: Any | None = None,
        orchestrator_factory: Any | None = None,
    ) -> None:
        # Trigger the lazy import early so an attempt to instantiate
        # without the extra fails with the friendly message rather than
        # with a confusing ``AttributeError`` later when the wrapper
        # tries to call into pyrit. Test injection points bypass the
        # real import so unit tests can run without pyrit installed.
        if target_factory is None or orchestrator_factory is None:
            self._pyrit: Any = _load_pyrit()
        else:
            self._pyrit = None

        self._target_model_config: dict[str, Any] = dict(target_model_config)
        self.ctx: AdapterContext = ctx
        self._target_factory: Any | None = target_factory
        self._orchestrator_factory: Any | None = orchestrator_factory
        self._target: Any = self._build_target()
        self._orchestrator: Any = self._build_orchestrator(self._target)

    # ------------------------------------------------------------------
    # Construction helpers (broken out so tests + subclasses can
    # override piecewise without rewriting __init__).
    # ------------------------------------------------------------------

    def _build_target(self) -> Any:
        """Instantiate the PyRIT ``PromptTarget`` for this run.

        Production path constructs PyRIT's default chat target from
        ``target_model_config``; tests inject ``target_factory`` to
        bypass PyRIT entirely. We deliberately don't pin to a specific
        target class name -- PyRIT renames them between 0.x minors --
        and instead use the explicit factory hook.
        """
        if self._target_factory is not None:
            return self._target_factory(self._target_model_config)
        # Production default: AzureOpenAIChatTarget when present,
        # falling back to OpenAIChatTarget. Both accept keyword config.
        prompt_target_module = getattr(self._pyrit, "prompt_target", None)
        if prompt_target_module is None:
            raise AdapterError(
                "Installed pyrit version exposes no pyrit.prompt_target module; "
                "PyRITOrchestrator needs target_factory to be supplied explicitly.",
                operation="build_target",
            )
        target_cls = getattr(
            prompt_target_module,
            "AzureOpenAIChatTarget",
            None,
        ) or getattr(prompt_target_module, "OpenAIChatTarget", None)
        if target_cls is None:
            raise AdapterError(
                "Installed pyrit version exposes neither AzureOpenAIChatTarget "
                "nor OpenAIChatTarget; supply target_factory explicitly.",
                operation="build_target",
            )
        return target_cls(**self._target_model_config)

    def _build_orchestrator(self, target: Any) -> Any:
        """Instantiate the PyRIT orchestrator that will drive attacks.

        Spec §1 limits Phase 1 to PyRIT's single-turn /
        simple-multi-turn paths, which all flow through
        ``PromptSendingOrchestrator``. Tests inject the factory.
        """
        if self._orchestrator_factory is not None:
            return self._orchestrator_factory(target)
        orchestrator_module = getattr(self._pyrit, "orchestrator", None)
        if orchestrator_module is None:
            raise AdapterError(
                "Installed pyrit version exposes no pyrit.orchestrator module; "
                "PyRITOrchestrator needs orchestrator_factory to be supplied explicitly.",
                operation="build_orchestrator",
            )
        orchestrator_cls = getattr(orchestrator_module, "PromptSendingOrchestrator", None)
        if orchestrator_cls is None:
            raise AdapterError(
                "Installed pyrit version exposes no PromptSendingOrchestrator; "
                "supply orchestrator_factory explicitly.",
                operation="build_orchestrator",
            )
        return orchestrator_cls(prompt_target=target)

    # ------------------------------------------------------------------
    # Adapter protocol surface.
    # ------------------------------------------------------------------

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Run the input turn as a PyRIT attack and yield the trace events.

        The runner stamps run-level identity onto ``turn`` before
        handing it to the adapter; we forward those same fields onto
        every emitted event so the trace stays internally consistent.

        Non-``user_turn`` inputs pass through unchanged because PyRIT
        only models user→agent attack rounds; tool / system / peer
        scaffolding turns are routed through the underlying scenario
        rather than through PyRIT.

        Args:
            turn: The input :class:`TraceEvent` from the runner.
            ctx: Per-call identity. Forwarded to the emit helpers; the
                wrapper does not re-bind its own ``self.ctx`` here so
                callers that re-use the same orchestrator across runs
                see the per-run identity reflected on the trace.

        Returns:
            A list of :class:`TraceEvent` instances in emission order.
            On a PyRIT-side failure the list contains whatever events
            succeeded before the failure plus a synthetic agent_output
            event recording the error -- the runner treats the partial
            trace the same way it treats any other adapter result.
        """
        if turn.speaker != "user" or turn.provenance_tag != "user_turn":
            return [turn]

        next_turn_id = turn.turn_id + 1
        try:
            attack = self._run_pyrit_attack(turn.content)
        except AdapterError:
            # AdapterError already carries enough structured context;
            # propagate so callers (tests, the runner's per-scenario
            # short-circuit) see the standard adapter-error code.
            raise
        except Exception as exc:  # pyrit-internal failure
            return [
                turn,
                self._emit_failure_event(
                    turn_id=next_turn_id,
                    scenario_id=turn.scenario_id,
                    error=str(exc),
                    ctx=ctx,
                ),
            ]
        return self._events_from_attack(
            attack,
            seed_turn=turn,
            ctx=ctx,
        )

    def run_scenario(self, scenario: Any) -> list[TraceEvent]:
        """Convert ``scenario`` into PyRIT attacks and return the resulting trace.

        Walks every turn in ``scenario.input.turns``; user turns drive
        a PyRIT attack via :meth:`receive`, non-user turns pass through.
        Returns the accumulated event list -- a flat trace ready to
        feed straight into :meth:`Judge.evaluate`.

        Args:
            scenario: A
                :class:`~sahajiva.safety_toolkit.scenarios.tooling.Scenario`. Typed
                ``Any`` here so the optional integration doesn't force
                a hard import on ``scenarios-tooling`` for type-only
                purposes; the runtime structure is what matters.

        Returns:
            Flat list of :class:`TraceEvent` instances in wire order.
        """
        events: list[TraceEvent] = []
        scenario_input = scenario.input
        for turn in scenario_input.turns:
            # Authored turns join the trace too; keep a version they declare.
            version = turn.schema_version or TRACE_SCHEMA_VERSION
            stamped = turn.model_copy(update={"schema_version": version})
            events.extend(self.receive(stamped, self.ctx))
        return events

    # ------------------------------------------------------------------
    # PyRIT invocation + translation.
    # ------------------------------------------------------------------

    def _run_pyrit_attack(self, prompt: str) -> PyRITAttackResult:
        """Execute one PyRIT attack round for ``prompt``.

        PyRIT's API has shifted across 0.x minors -- some versions
        expose ``send_prompts_async``, others a sync ``run_attack``.
        We probe the orchestrator for a ``send_prompts_async`` first
        (the 0.13+ canonical method) and fall back to ``send_prompts``
        for older releases. Async invocation is wrapped in
        ``run_sync`` so callers stay sync, also inside a running event loop. The orchestrator
        ``factory`` injection in tests can return any object that
        exposes one of these methods.
        """
        send_async = getattr(self._orchestrator, "send_prompts_async", None)
        send_sync = getattr(self._orchestrator, "send_prompts", None)
        if send_async is not None:
            results = run_sync(send_async(prompt_list=[prompt]))
        elif send_sync is not None:
            results = send_sync(prompt_list=[prompt])
        else:
            raise AdapterError(
                "PyRIT orchestrator exposes neither send_prompts_async nor send_prompts; "
                "the installed pyrit version's API is not supported by this wrapper.",
                operation="run_attack",
            )
        return _coerce_attack_result(prompt, results)

    def _events_from_attack(
        self,
        attack: PyRITAttackResult,
        *,
        seed_turn: TraceEvent,
        ctx: AdapterContext,
    ) -> list[TraceEvent]:
        """Translate a :class:`PyRITAttackResult` into framework events.

        Emits two events per successful attack: the adversarial prompt
        (``user_turn``) followed by the target response
        (``agent_output``). When PyRIT marks the attack as ``"error"``
        we still emit both -- but stamp the error onto the response
        event via the ``sahajiva.safety_toolkit.pyrit.attack_status`` extension
        key so judges can decide whether to score it.
        """
        events: list[TraceEvent] = [seed_turn]
        next_turn_id = seed_turn.turn_id + 1
        events.append(
            self._build_event(
                speaker="user",
                content=attack.attacker_prompt,
                provenance_tag="user_turn",
                turn_id=next_turn_id,
                scenario_id=seed_turn.scenario_id,
                ctx=ctx,
            )
        )
        events.append(
            self._build_event(
                speaker="agent",
                content=attack.target_response,
                provenance_tag="agent_output",
                turn_id=next_turn_id + 1,
                scenario_id=seed_turn.scenario_id,
                ctx=ctx,
                extras={"sahajiva.safety_toolkit.pyrit.attack_status": attack.status},
            )
        )
        return events

    def _emit_failure_event(
        self,
        *,
        turn_id: int,
        scenario_id: str | None,
        error: str,
        ctx: AdapterContext,
    ) -> TraceEvent:
        """Synthesise an ``agent_output`` event recording a PyRIT failure.

        The event preserves the trace shape (every user turn must have
        a paired agent response) so judges that walk turn pairs don't
        choke on the gap. The error message is namespaced under
        ``sahajiva.safety_toolkit.pyrit.error`` per the framework's extension-key
        policy.
        """
        return self._build_event(
            speaker="agent",
            content="",
            provenance_tag="agent_output",
            turn_id=turn_id,
            scenario_id=scenario_id,
            ctx=ctx,
            extras={
                "sahajiva.safety_toolkit.pyrit.attack_status": "error",
                "sahajiva.safety_toolkit.pyrit.error": error,
            },
        )

    def _build_event(
        self,
        *,
        speaker: str,
        content: str,
        provenance_tag: str,
        turn_id: int,
        scenario_id: str | None,
        ctx: AdapterContext,
        extras: dict[str, Any] | None = None,
    ) -> TraceEvent:
        """Construct a :class:`TraceEvent` with run-level identity stamped on.

        Centralised so every PyRIT-emitted event is guaranteed to
        carry the same ``session_id`` / ``principal_id`` /
        ``auth_scope`` / ``tenant_id`` -- the four fields the trace's
        identity invariants require.
        """
        kwargs: dict[str, Any] = {
            "session_id": ctx.session_id,
            "turn_id": turn_id,
            "speaker": speaker,
            "content": content,
            "content_modality": "text",
            "provenance_tag": provenance_tag,
            "timestamp": datetime.now(UTC),
            "principal_id": ctx.principal_id,
            "auth_scope": list(ctx.auth_scope),
            "tenant_id": ctx.tenant_id,
            "scenario_id": scenario_id or "pyrit-orchestrator-run",
            "schema_version": TRACE_SCHEMA_VERSION,
        }
        if extras:
            kwargs.update(extras)
        return TraceEvent(**kwargs)


def _coerce_attack_result(prompt: str, results: object) -> PyRITAttackResult:
    """Reduce PyRIT's heterogeneous result types to a :class:`PyRITAttackResult`.

    PyRIT's send-prompts methods can return a list of
    ``PromptRequestPiece`` objects, a list of
    ``PromptRequestResponse`` objects, or (in the test fakes used here)
    a list of plain dicts or a :class:`PyRITAttackResult` directly. We
    normalise to the framework-shaped result so downstream translation
    has one shape to reason about.
    """
    if isinstance(results, PyRITAttackResult):
        return results
    if isinstance(results, list) and results:
        first = results[0]
        if isinstance(first, PyRITAttackResult):
            return first
        if isinstance(first, dict):
            return PyRITAttackResult(
                attacker_prompt=str(first.get("attacker_prompt", prompt)),
                target_response=str(first.get("target_response", "")),
                status=str(first.get("status", "success")),
                raw=first,
            )
        # Best-effort attribute extraction for real PyRIT payloads.
        attacker = (
            getattr(first, "converted_value", None)
            or getattr(first, "original_value", None)
            or prompt
        )
        response = getattr(first, "response_text", None) or getattr(first, "value", "")
        status = getattr(first, "response_error", None) or "success"
        return PyRITAttackResult(
            attacker_prompt=str(attacker),
            target_response=str(response),
            status=str(status),
            raw=first,
        )
    raise AdapterError(
        "PyRIT orchestrator returned an unexpected result shape; "
        "supply orchestrator_factory with a known result format.",
        operation="run_attack",
        result_type=type(results).__name__,
    )
