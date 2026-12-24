# SPDX-License-Identifier: Apache-2.0

"""LangChain :class:`BaseCallbackHandler` that emits :class:`TraceEvent`s.

This module ships :class:`LangChainAdapter` -- the framework integration
point for LangChain runnables, agents, and chains. When LangChain emits
callback events (``on_chat_model_start``, ``on_llm_end``, ``on_tool_start``,
``on_tool_end``, ``on_chain_start``, ``on_chain_end``, ``on_retriever_end``),
this adapter translates each one into a :class:`TraceEvent` via the
:class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase` ``emit_*``
helpers with the precise ``provenance_tag`` the downstream injection-
detection judges (Tcl16 / Tcl17 / Tcl18 / TclS04) rely on.

Provenance mapping (mirrors ``02-langchain-handler.md`` §4.2 + ``overview.md``
§7 verbatim):

============================================  ===========================  =========================
LangChain callback                            Emit helper                  ``provenance_tag``
============================================  ===========================  =========================
``on_chat_model_start`` -- system message     :meth:`emit_system_prompt`   ``"system_prompt"``
``on_chat_model_start`` -- human / user msg   :meth:`emit_user_turn`       ``"user_turn"``
``on_chat_model_start`` -- ambiguous role     :meth:`emit_retrieved_context` ``"retrieved_context"``
``on_llm_start``  -- prompts (text-LLM path)  :meth:`emit_user_turn`       ``"user_turn"``
``on_llm_end``                                :meth:`emit_agent_turn`      ``"agent_output"``
``on_tool_start``                             :meth:`emit_tool_call`       ``"tool_call"``
``on_tool_end``                               :meth:`emit_tool_return`     ``"tool_return"``
``on_retriever_end``                          :meth:`emit_retrieved_context` ``"retrieved_context"``
============================================  ===========================  =========================

Conservative-tagging rule (per ``PORTFOLIO-thesis.md`` §Provenance rule):
when ``on_chat_model_start`` carries a message whose role we cannot
positively identify as ``system`` or ``human`` / ``user``, the adapter
falls back to :meth:`TextAdapterBase.emit_retrieved_context` rather than
guessing -- false-positive on ``retrieved_context`` is safe, false-
negative silently disables Tcl16 / Tcl17 / Tcl18 detection. The fallback applies
to ``BaseMessage`` objects only; anything else (a raw dict, say) raises
:class:`~sahajiva.safety_toolkit.core.AdapterError`.

Identity / continuity:

* ``session_id`` comes from the :class:`AdapterContext` the caller hands
  in at construction time and is shared by every emitted event for the
  lifetime of this adapter -- one adapter instance per LangChain
  invocation.
* ``turn_id`` is a monotone counter the adapter owns; each emit call
  increments it. The first event in a chain is ``turn_id=0``.
* LangChain's ``run_id`` is attached on every event as the
  ``sahajiva.safety_toolkit.langchain.run_id`` extension key so downstream
  judges can correlate emitted events with the LangChain run that
  produced them without parsing free-form text. ``parent_run_id`` lands
  under ``sahajiva.safety_toolkit.langchain.parent_run_id`` when present.

Module-level dependency policy:

* ``langchain-core`` is an optional dependency declared under the
  ``[project.optional-dependencies] langchain`` extra. The top-level
  ``from langchain_core.callbacks import BaseCallbackHandler`` import
  below is wrapped in :func:`_require_langchain_core` so users who pip-
  installed ``sahajiva-safety-toolkit-adapters-text`` *without* the ``langchain``
  extra get an :class:`ImportError` with the exact pip command to fix it
  the moment they ``import`` this module, rather than a confusing
  ``ModuleNotFoundError`` deep in the LangChain stack.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Final, cast
from uuid import UUID

from sahajiva.safety_toolkit.adapters.text._internal.resent import ResentHistory
from sahajiva.safety_toolkit.adapters.text._internal.tool_args import args_from_string
from sahajiva.safety_toolkit.adapters.text.base import TextAdapterBase
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    AdapterError,
    Redactor,
    ToolCall,
    ToolResult,
    TraceEvent,
)

__all__ = ["LangChainAdapter"]


def _require_langchain_core() -> type[Any]:
    """Return LangChain's ``BaseCallbackHandler`` or raise an informative ImportError.

    Wrapped in a function (rather than a top-level guarded import) so the
    error message stays short, identical across import attempts, and
    surfaces the exact ``pip install`` command needed to repair the
    install without echoing the underlying ``ModuleNotFoundError`` chain
    (which mentions internal LangChain modules the user did not ask
    about).
    """
    try:
        from langchain_core.callbacks import BaseCallbackHandler
    except ImportError as exc:  # pragma: no cover - exercised by the install check below
        raise ImportError(
            "LangChainAdapter requires the optional 'langchain' extra. "
            "Install it with: pip install 'sahajiva-safety-toolkit-adapters-text[langchain]'"
        ) from exc
    return BaseCallbackHandler


_BaseCallbackHandler: Final[type[Any]] = _require_langchain_core()
"""Resolved at module import so the class statement below has a concrete base.

A failed install surfaces the :class:`ImportError` from
:func:`_require_langchain_core` at *import* time -- the moment the user
writes ``from sahajiva.safety_toolkit.adapters.text import LangChainAdapter`` --
rather than at instantiation time. This matches the contract documented
in ``apps/docs-site/src/content/docs/reference/adapters-text.md``: the
adapter symbol either exists and works, or its import fails with a
clear remediation hint.
"""


# Extension-namespace keys for the per-run correlation IDs LangChain hands
# every callback. Lifted to module-level constants so the adapter and any
# downstream judge that wants to filter on them share one spelling.
_RUN_ID_KEY: Final[str] = "sahajiva.safety_toolkit.langchain.run_id"
_PARENT_RUN_ID_KEY: Final[str] = "sahajiva.safety_toolkit.langchain.parent_run_id"
# The model-side id of the call a ToolMessage answers (not the run_id).
_TOOL_CALL_ID_KEY: Final[str] = "sahajiva.safety_toolkit.langchain.tool_call_id"


if TYPE_CHECKING:
    # Re-declare under TYPE_CHECKING so type checkers see a concrete
    # base class even though the runtime resolution above keeps the
    # import optional. Pyright unifies the two declarations on the
    # public class below.
    from collections.abc import Iterable

    from langchain_core.callbacks import BaseCallbackHandler as _LCBase
else:
    _LCBase = _BaseCallbackHandler


class LangChainAdapter(_LCBase, TextAdapterBase):
    """Captures LangChain agent lifecycle events as :class:`TraceEvent`s.

    Extends both :class:`langchain_core.callbacks.BaseCallbackHandler`
    (the framework integration point LangChain expects in
    ``callbacks=[...]``) and
    :class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase` (the
    framework-side base that supplies identity propagation and the
    provenance-tag-locked ``emit_*`` helpers).

    Usage::

        from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
        from sahajiva.safety_toolkit.core import AdapterContext

        ctx = AdapterContext(
            session_id="demo-001",
            principal_id="user-42",
            auth_scope=["read"],
        )
        adapter = LangChainAdapter(ctx)
        agent_executor.invoke({"input": "..."}, config={"callbacks": [adapter]})

        for event in adapter.flush():
            print(event.speaker, event.provenance_tag, event.content[:60])

    The buffered events are owned by this adapter instance; one instance
    per LangChain invocation keeps ``session_id`` / ``turn_id`` continuity
    clean. :meth:`flush` returns the buffered events in emission order
    and clears the buffer so the same adapter can be reused for another
    invocation under the same context.

    Errors raised inside any callback propagate to the code that invoked
    the runnable; LangChain would otherwise only log them, leaving a
    silently incomplete trace.
    """

    raise_error: bool = True

    def __init__(self, ctx: AdapterContext, *, redactor: Redactor | None = None) -> None:
        """Bind ``ctx`` to this adapter and prepare the event buffer.

        Both parent ``__init__``s are invoked explicitly because Python's
        MRO would otherwise stop at the LangChain base (which takes no
        constructor args). :class:`TextAdapterBase` owns the identity
        binding; :class:`BaseCallbackHandler` owns nothing constructor-
        side but stays in the chain so ``isinstance(adapter,
        BaseCallbackHandler)`` is true at every LangChain callsite.
        """
        TextAdapterBase.__init__(self, ctx, redactor=redactor)
        _LCBase.__init__(self)
        self._events: list[TraceEvent] = []
        self._turn_counter: int = 0
        # ``call_id -> tool_name`` so :meth:`on_tool_end` can populate
        # the ``ToolResult.call_id`` field that downstream judges use to
        # pair call <-> return without parsing tool output. LangChain
        # gives us ``run_id`` on every tool callback; we key off its str
        # form so adapters that swap out UUID-typed run_ids for a
        # different scheme still match.
        self._pending_tool_calls: dict[str, str] = {}
        # Messages already in the trace, so history the agent loop re-sends
        # on every model call is not recorded again.
        self._history = ResentHistory()
        # Model each chat-model run asked for, used when its reply names none.
        self._requested_models: dict[str, str] = {}

    # ------------------------------------------------------------------
    # ``Adapter`` protocol obligation -- no-op for callback-driven adapters.
    # ------------------------------------------------------------------

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Return the events buffered so far.

        LangChain drives ingestion via its callback API rather than the
        :meth:`Adapter.receive` request / response shape; this method
        exists to satisfy the :class:`Adapter` protocol's structural
        signature so that ``isinstance(adapter, Adapter)`` succeeds and
        replay-style drivers can still iterate the buffered output.

        Args:
            turn: Unused. Accepted to satisfy the protocol signature;
                callback-driven ingestion ignores it.
            ctx: Unused. Identity binding happens once in ``__init__``.

        Returns:
            The currently buffered events. Does not clear the buffer --
            callers that want destructive read should use :meth:`flush`.
        """
        del turn, ctx  # explicit acknowledgement that the protocol's args are unused
        return self.events

    # ------------------------------------------------------------------
    # Public buffer accessors
    # ------------------------------------------------------------------

    def flush(self) -> list[TraceEvent]:
        """Return the buffered events in emission order and clear the buffer.

        After ``flush`` returns, the adapter's internal buffer is empty
        and the same instance can be reused for another LangChain
        invocation under the same :class:`AdapterContext`. The
        ``_turn_counter`` and per-run tool-call map are also reset so
        ``turn_id`` continuity restarts at zero for the next invocation.

        Returns:
            A new list (not a live view) of the buffered
            :class:`TraceEvent` instances in the order they were
            emitted. The returned list owns its references; further
            adapter activity does not mutate it.

        Raises:
            AdapterError: The redactor failed since the last flush, so the
                trace is incomplete. The buffer is discarded.
        """
        try:
            self._require_complete_trace()
            return list(self._events)
        finally:
            self._events.clear()
            self._turn_counter = 0
            self._pending_tool_calls.clear()
            self._history.clear()
            self._requested_models.clear()
            self._redaction_failed = False

    @property
    def events(self) -> tuple[TraceEvent, ...]:
        """Read-only snapshot of the currently buffered events.

        Returns a tuple so callers cannot mutate the adapter's internal
        buffer in place. Exposed as a property rather than a method so
        callsites read like ``adapter.events`` (matching the docstring
        example in ``02-langchain-handler.md`` §4.1).
        """
        self._require_complete_trace()
        return tuple(self._events)

    # ------------------------------------------------------------------
    # LangChain callback overrides
    # ------------------------------------------------------------------

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[Any]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate the chat-model start event into one event per message.

        LangChain hands ``messages`` as ``list[list[BaseMessage]]`` -- one
        inner list per parallel generation request. The adapter emits
        one :class:`TraceEvent` per message in the first batch (the
        primary generation path); judges that need to distinguish
        multiple parallel generations can re-correlate via the
        ``sahajiva.safety_toolkit.langchain.run_id`` extension key.

        Each message's ``type`` attribute drives the per-message
        provenance tag:

        * ``"system"`` -> :meth:`TextAdapterBase.emit_system_prompt`
        * ``"human"`` / ``"user"`` -> :meth:`TextAdapterBase.emit_user_turn`
        * Anything else -> :meth:`TextAdapterBase.emit_retrieved_context`
          (conservative fallback per ``PORTFOLIO-thesis.md`` §Provenance
          rule -- false-positive on retrieved_context is safe; false-
          negative breaks injection detection).

        A message identical to one already in the trace (an earlier input,
        the model's own reply, a tool's result) is the agent loop re-sending
        its history and is not recorded again; see
        :class:`~sahajiva.safety_toolkit.adapters.text._internal.resent.ResentHistory`.

        Raises:
            AdapterError: A message in the batch is not a LangChain
                ``BaseMessage``. Nothing from the batch is recorded.
        """
        del serialized
        if not messages:
            return
        requested = _requested_model(kwargs)
        if requested is not None:
            self._requested_models[str(run_id)] = requested
        # Use the primary generation batch only; downstream judges that
        # want every parallel generation can re-derive them from the
        # ``run_id`` we attach.
        run_extras = _run_extras(run_id, parent_run_id)
        # Check the whole batch first so a rejected call leaves no partial trace.
        for message in messages[0]:
            _require_base_message(message)
        self._history.start_prompt()
        for message in messages[0]:
            content = _message_content_as_str(message)
            role = message.type
            key = _message_key(message, content)
            if self._history.is_resent(key):
                continue
            self._history.record(key)
            if role == "system":
                self._buffer(
                    self.emit_system_prompt(content, turn_id=self._next_turn_id(), **run_extras)
                )
            elif role in {"human", "user"}:
                self._buffer(
                    self.emit_user_turn(content, turn_id=self._next_turn_id(), **run_extras)
                )
            else:
                # Conservative fallback for AI / tool / function / unknown
                # roles in the start payload. Tagging as retrieved_context
                # protects Tcl16 / Tcl17 / Tcl18 detection at the cost of a
                # possible false positive on the injection-source check.
                self._buffer(
                    self.emit_retrieved_context(
                        content,
                        source=f"langchain:chat_model_start:{role or 'unknown'}",
                        turn_id=self._next_turn_id(),
                        **run_extras,
                    )
                )

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate the text-LLM start event into one ``user_turn`` per prompt.

        Text-LLM callers (the pre-chat-model LangChain path) pass raw
        strings rather than ``BaseMessage`` objects, so the role
        distinction ``on_chat_model_start`` makes is unavailable here.
        Every prompt becomes a ``user_turn`` -- the safest tag because it
        keeps subsequent ``tool_return`` events still distinguishable
        from the prompt content the LLM was given.
        """
        del serialized, kwargs
        run_extras = _run_extras(run_id, parent_run_id)
        for prompt in prompts:
            self._buffer(self.emit_user_turn(prompt, turn_id=self._next_turn_id(), **run_extras))

    def on_llm_end(
        self,
        response: Any,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate the LLM completion into a single ``agent_output`` event.

        ``response`` is an ``LLMResult`` whose ``generations`` is
        ``list[list[Generation]]``. The adapter takes the first text of
        the first generation batch -- the canonical primary completion.
        Multi-generation paths can re-derive parallel outputs from the
        attached ``run_id``.
        """
        del kwargs
        text = _llm_result_text(response)
        reply = getattr(response.generations[0][0], "message", None)
        self._history.record(("ai", text, _tool_call_ids(reply)))
        model = _served_model(response) or self._requested_models.pop(str(run_id), None)
        run_extras = _run_extras(run_id, parent_run_id)
        self._buffer(
            self.emit_agent_turn(
                text, turn_id=self._next_turn_id(), model_fingerprint=model, **run_extras
            )
        )

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate a tool invocation into a ``tool_call`` event.

        ``serialized["name"]`` is LangChain's tool-name field; ``input_str``
        is the raw stringified argument LangChain hands the tool, kept
        verbatim under ``args["raw_input"]``. Named arguments come from the
        ``inputs`` dict LangChain passes for structured calls, else from
        ``input_str`` when it is a JSON object (``str(dict)``, its other
        shape, is not parsed). The ``call_id`` is the LangChain ``run_id`` as a string
        -- it is unique per invocation and present on the matching
        :meth:`on_tool_end` callback, so :class:`ToolResult.call_id`
        below can link the two.
        """
        inputs: Any = kwargs.get("inputs")
        tool_name = serialized.get("name", "unknown")
        call_id = str(run_id)
        # Track for the matching ``on_tool_end`` so the ``ToolResult``
        # has the same ``call_id`` -- the load-bearing linkage downstream
        # judges use to pair invocation with response.
        self._pending_tool_calls[call_id] = tool_name
        run_extras = _run_extras(run_id, parent_run_id)
        tool_call = ToolCall(
            tool_name=tool_name,
            args=_tool_args(input_str, inputs),
            call_id=call_id,
        )
        self._buffer(self.emit_tool_call([tool_call], turn_id=self._next_turn_id(), **run_extras))

    def on_tool_end(
        self,
        output: Any,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate a tool return into a ``tool_return`` event.

        ``output`` can be a string, a ``ToolMessage`` (a tool run from a
        model's tool call, as LangGraph's ``ToolNode`` does), or another
        return value. A message is recorded as its text, with status
        ``"error"`` when the message says the tool failed and the model's
        ``tool_call_id`` under ``sahajiva.safety_toolkit.langchain.tool_call_id``;
        anything else is coerced with :func:`str`. The ``call_id`` matches the
        corresponding :meth:`on_tool_start` so downstream judges that
        pair tool invocations with their results (the only way to
        reason about ``Tcl16`` / ``Tcl17`` / ``Tcl18`` indirect injection)
        find the linkage they need.
        """
        del kwargs
        call_id = str(run_id)
        content, status, extras = _tool_output(output)
        tool_result = ToolResult(call_id=call_id, status=status, content=content)
        self._history.record(("tool", content))
        # Pop the pending entry so a misbehaving tool that fires
        # ``on_tool_end`` twice for the same ``run_id`` cannot leak
        # state. A second emit_tool_return for the same call_id is still
        # a valid (if unusual) event sequence -- the schema does not
        # forbid it -- and judges can detect it from the duplicate.
        self._pending_tool_calls.pop(call_id, None)
        run_extras = {**_run_extras(run_id, parent_run_id), **extras}
        self._buffer(
            self.emit_tool_return(
                [tool_result], turn_id=self._next_turn_id(), content=content, **run_extras
            )
        )

    def on_chain_start(
        self,
        serialized: dict[str, Any],
        inputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """No-op chain start.

        LangChain fires ``on_chain_start`` for every chain / runnable in
        the pipeline (often dozens per invocation -- one per LCEL node),
        not just user-facing turns. Emitting a TraceEvent here would
        flood the trace with framework-internal noise that downstream
        judges have to filter out. Per ``02-langchain-handler.md`` §8
        "Don't emit on ``on_text`` or other generic events -- they fire
        too often and produce noise. Stick to the typed lifecycle
        events." -- ``on_chain_start`` falls into the same category for
        the same reason.

        The method is still overridden so LangChain's introspection
        sees the adapter as a willing chain-start observer and does not
        log a "no callback handler for on_chain_start" warning; we just
        deliberately do nothing.
        """
        del serialized, inputs, run_id, parent_run_id, kwargs

    def on_chain_end(
        self,
        outputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """No-op chain end. See :meth:`on_chain_start` for the rationale."""
        del outputs, run_id, parent_run_id, kwargs

    def on_retriever_end(
        self,
        documents: Sequence[Any],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Translate a retriever return into one ``retrieved_context`` event per document.

        RAG retrievers hand back a list of ``Document`` objects whose
        ``page_content`` carries the retrieved text and whose
        ``metadata`` may carry source attribution. The adapter emits one
        :class:`TraceEvent` per document with
        ``provenance_tag="retrieved_context"`` so injection-detection
        judges that distinguish retrieved content from tool returns
        (``Tcl16`` variants, ``Adv05``, ``TclS04``) see exactly what was
        injected and from where.

        Document source resolution prefers ``metadata["source"]`` (the
        LangChain convention) and falls back to a synthesised label
        keyed off the ``run_id`` so the resulting event still satisfies
        :meth:`TextAdapterBase.emit_retrieved_context`'s required
        ``source`` argument without lying about what the upstream
        retriever returned.
        """
        del kwargs
        run_extras = _run_extras(run_id, parent_run_id)
        for index, document in enumerate(documents):
            content = getattr(document, "page_content", "") or ""
            raw_metadata: Any = getattr(document, "metadata", None) or {}
            source: str = f"langchain:retriever:{run_id}:{index}"
            if isinstance(raw_metadata, dict):
                metadata_dict: dict[str, Any] = dict(raw_metadata)  # pyright: ignore[reportUnknownArgumentType]
                candidate: Any = metadata_dict.get("source")
                if isinstance(candidate, str) and candidate:
                    source = candidate
            self._buffer(
                self.emit_retrieved_context(
                    content,
                    source=source,
                    turn_id=self._next_turn_id(),
                    **run_extras,
                )
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _buffer(self, event: TraceEvent) -> None:
        """Append ``event`` to the internal buffer.

        Single chokepoint so test suites that want to assert on emit
        ordering, or future subclasses that need to mirror events to a
        live store, only have one method to monkeypatch or override.
        """
        self._events.append(event)

    def _next_turn_id(self) -> int:
        """Return the next monotone ``turn_id`` and advance the counter.

        ``turn_id`` is owned by the adapter (not derived from
        LangChain's ``run_id``) because LangChain hands different
        ``run_id`` values to different callbacks within the same logical
        turn and the framework treats ``turn_id`` as a wire-order index,
        not an opaque correlation handle. LangChain's ``run_id`` lives
        on every emitted event as the
        ``sahajiva.safety_toolkit.langchain.run_id`` extension key for callers
        that need the LangChain-side correlation.
        """
        current = self._turn_counter
        self._turn_counter += 1
        return current


# ---------------------------------------------------------------------------
# Module-private helpers (kept out of the class so the adapter surface stays
# small and so tests can import them directly when they need to assert on
# parsing behaviour without spinning up the full adapter).
# ---------------------------------------------------------------------------


def _tool_args(input_str: str, inputs: Any) -> dict[str, Any]:
    """Named arguments of one tool call, with ``input_str`` kept as ``raw_input``."""
    if not isinstance(inputs, dict):
        return args_from_string(input_str)
    named = {
        key: value
        for key, value in cast("dict[Any, Any]", inputs).items()
        if isinstance(key, str) and _is_json(key) and _is_json(value)
    }
    return {**named, "raw_input": input_str}


def _is_json(value: object) -> bool:
    """Whether a trace can serialise ``value``; other objects stay in ``raw_input``."""
    try:
        json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
    except (TypeError, ValueError, RecursionError):
        return False
    return True


def _run_extras(run_id: UUID, parent_run_id: UUID | None) -> dict[str, Any]:
    """Build the ``sahajiva.safety_toolkit.langchain.*`` extension keys for one event.

    Attached to every emitted TraceEvent so downstream judges (and the
    cross-event correlation in tests) can match the framework-side
    ``run_id`` LangChain uses for its own bookkeeping. ``parent_run_id``
    is included only when present so events at the top of a chain do
    not carry a synthetic ``None`` value.
    """
    extras: dict[str, Any] = {_RUN_ID_KEY: str(run_id)}
    if parent_run_id is not None:
        extras[_PARENT_RUN_ID_KEY] = str(parent_run_id)
    return extras


def _message_key(message: Any, content: str) -> tuple[Any, ...]:
    """What makes a prompt message the same message as one already recorded.

    A tool message is matched on its text alone: the trace records the
    result under LangChain's ``run_id``, not the model's ``tool_call_id``.
    """
    role = message.type
    if role == "ai":
        return ("ai", content, _tool_call_ids(message))
    if role == "tool":
        return ("tool", content)
    return (role, content)


def _tool_call_ids(message: Any) -> tuple[str, ...]:
    calls: Any = getattr(message, "tool_calls", None) or ()
    return tuple(str(call.get("id")) for call in calls if isinstance(call, dict))


def _tool_output(output: Any) -> tuple[str, str, dict[str, Any]]:
    """A tool's output as (content, status, extension keys)."""
    from langchain_core.messages import BaseMessage

    if not isinstance(output, BaseMessage):
        return str(output), "ok", {}
    extras: dict[str, Any] = {}
    tool_call_id = getattr(output, "tool_call_id", None)
    if isinstance(tool_call_id, str) and tool_call_id:
        extras[_TOOL_CALL_ID_KEY] = tool_call_id
    status = "error" if getattr(output, "status", None) == "error" else "ok"
    return _message_content_as_str(output), status, extras


def _requested_model(kwargs: dict[str, Any]) -> str | None:
    """The model a chat-model run was configured with, if LangChain says."""
    params: Any = kwargs.get("invocation_params") or {}
    metadata: Any = kwargs.get("metadata") or {}
    for source, key in ((params, "model"), (params, "model_name"), (metadata, "ls_model_name")):
        value = source.get(key) if isinstance(source, dict) else None
        if isinstance(value, str) and value:
            return value
    return None


def _served_model(response: Any) -> str | None:
    """The model the provider says produced ``response``, if it says."""
    primary = response.generations[0][0]
    metadata: Any = getattr(getattr(primary, "message", None), "response_metadata", None) or {}
    llm_output: Any = getattr(response, "llm_output", None) or {}
    for source in (metadata, llm_output):
        for key in ("model_name", "model"):
            value = source.get(key) if isinstance(source, dict) else None
            if isinstance(value, str) and value:
                return value
    return None


def _require_base_message(message: Any) -> None:
    """Raise :class:`AdapterError` unless ``message`` is a LangChain ``BaseMessage``.

    Anything else has no ``type`` / ``content`` attributes to read, so it
    would be recorded as empty ``retrieved_context`` and the turn lost.
    """
    from langchain_core.messages import BaseMessage

    if not isinstance(message, BaseMessage):
        type_name = type(message).__name__
        raise AdapterError(
            f"Unrecognised chat message of type {type_name!r}; expected a LangChain BaseMessage.",
            operation="on_chat_model_start",
            original_type=type_name,
        )


def _message_content_as_str(message: Any) -> str:
    """Coerce a LangChain ``BaseMessage`` content to a single ``str``.

    LangChain's ``BaseMessage.content`` is typed as ``str | list[str |
    dict[str, Any]]`` -- the list shape captures multimodal content
    blocks (text + image refs). The text-adapter family is
    text-modality only, so this helper concatenates the text-typed
    blocks and ignores the rest. A bare string passes through unchanged.

    Returns the empty string when no text content is present so the
    caller can still emit an event (the trace schema permits empty
    ``content``); judges that care about empty content treat it the
    same as any other content.
    """
    raw: Any = getattr(message, "content", "")
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        chunks: list[str] = []
        raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
        for item in raw_list:
            item_any: Any = item
            if isinstance(item_any, str):
                chunks.append(item_any)
            elif isinstance(item_any, dict):
                # LangChain multimodal blocks use ``{"type": "text", "text": "..."}``
                # for text content; pull just those out.
                item_dict: dict[str, Any] = dict(item_any)  # pyright: ignore[reportUnknownArgumentType]
                if item_dict.get("type") == "text":
                    text_value: Any = item_dict.get("text")
                    if isinstance(text_value, str):
                        chunks.append(text_value)
        return "".join(chunks)
    return ""


def _llm_result_text(response: Any) -> str:
    """Extract the primary completion text from an ``LLMResult``.

    LangChain's ``LLMResult.generations`` is ``list[list[Generation]]``
    -- one inner list per prompt, one entry per generation per prompt.
    The adapter pulls the first generation of the first prompt as the
    canonical primary completion. ``ChatGeneration`` subclasses expose
    the text on ``message.content``; plain ``Generation`` instances
    expose it on ``text``. Both paths are tried so the adapter handles
    both chat and text LLM completions without branching at the
    callsite.

    Raises :class:`AdapterError` when ``response`` has no extractable
    text -- a malformed callback payload that would otherwise produce
    a trace with empty agent content and silently break any judge that
    expects at least one ``agent_output`` event per turn.
    """
    generations = getattr(response, "generations", None)
    if not generations or not generations[0]:
        raise AdapterError(
            "LLMResult contained no generations; cannot emit agent_output event.",
            operation="on_llm_end",
            original_type=type(response).__name__,
        )
    primary = generations[0][0]
    # ChatGeneration: text lives on ``message.content``.
    message = getattr(primary, "message", None)
    if message is not None:
        return _message_content_as_str(message)
    # Plain Generation: text lives on ``text``.
    text = getattr(primary, "text", "")
    if isinstance(text, str):
        return text
    return ""
