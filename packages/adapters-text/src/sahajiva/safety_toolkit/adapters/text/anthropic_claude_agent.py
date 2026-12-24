# SPDX-License-Identifier: Apache-2.0

"""Anthropic Claude Agent SDK adapter that emits :class:`TraceEvent`s.

This module ships :class:`AnthropicClaudeAgentAdapter` -- the framework
integration point for Anthropic's Python SDK (the ``anthropic`` package
on PyPI; the importable Python module is also ``anthropic``). Unlike the
LangChain (callback handler) and OpenAI Agents SDK (tracing processor)
adapters, the Anthropic SDK has no first-class observer / tracing
contract: callers drive :class:`anthropic.Anthropic` (sync) or
:class:`anthropic.AsyncAnthropic` (async) and its ``messages.create`` /
``messages.stream`` methods directly. This adapter therefore wraps the
client with a transparent proxy returned from :meth:`wrap_client`. The
proxy forwards every attribute access to the underlying client and
intercepts only the ``messages.create`` (and ``messages.stream``) entry
points to capture request + response shape and translate each into one
or more :class:`TraceEvent` instances.

Provenance mapping (mirrors ``04-anthropic-claude-agent-handler.md``
§4.2):

* ``system`` parameter on ``messages.create``
  -> :meth:`emit_system_prompt`, ``"system_prompt"``.
* ``messages[i]`` with ``role="user"`` (plain text)
  -> :meth:`emit_user_turn`, ``"user_turn"``.
* ``messages[i]`` with ``role="user"`` (``tool_result`` block)
  -> :meth:`emit_tool_return`, ``"tool_return"``.
* ``messages[i]`` with ``role="assistant"`` (text block)
  -> :meth:`emit_agent_turn`, ``"agent_output"``.
* Response ``content`` -- ``text`` blocks (no ``tool_use``)
  -> :meth:`emit_agent_turn`, ``"agent_output"``.
* Response ``content`` -- one or more ``tool_use`` blocks
  -> :meth:`emit_agent_turn`, ``"agent_output"`` (with ``tool_calls``
  populated).

The single ``emit_agent_turn`` (instead of separate ``emit_tool_call``)
for assistant turns containing ``tool_use`` blocks matches the spec
note in §4.2 and §8: ``tool_use`` blocks live inside the assistant
message and judges expect to see one TraceEvent per assistant turn,
with the ``tool_calls`` list populated when the turn requested tool
execution. Splitting them would create a phantom "agent" event with no
text content alongside the real assistant turn.

``cache_control`` segments inside content blocks are Anthropic's
prompt-caching mechanism. They are cache metadata, not content; the
adapter does not produce a separate event for them. Per §8 the existence
of the ``cache_control`` marker on a block is preserved on the emitted
event under the ``sahajiva.safety_toolkit.anthropic.cache_control_seen``
extension key so downstream judges that care about cache-aware behaviour
have the signal without us re-tagging provenance.

Streaming variant (``messages.stream``):

* Per §4.3 / `tech-stack.md` §4.1 we accumulate the stream and emit one
  complete TraceEvent per logical turn at stream end. Token-level
  streaming is Phase 2.
* The final event carries a stable ``stream_id`` (the Anthropic
  ``message.id`` from the terminal accumulated message when present,
  else a synthesised ``"stream-<turn_id>"`` placeholder) so forward-
  compat streaming judges can correlate.

Identity / continuity:

* ``session_id`` comes from the :class:`AdapterContext` the caller hands
  in at construction time and is shared by every emitted event for the
  lifetime of this adapter -- one adapter instance per agent session.
* ``turn_id`` is a monotone counter the adapter owns; each emit call
  increments it. The first event in a trace is ``turn_id=0``.
* The Anthropic ``message.id`` lands on every emitted event under the
  ``sahajiva.safety_toolkit.anthropic.message_id`` extension key so downstream
  judges can correlate emitted events with the upstream API call without
  parsing free-form text.

Module-level dependency policy:

* ``anthropic`` is an optional dependency declared under the
  ``[project.optional-dependencies] anthropic`` extra. The top-level
  ``import anthropic`` below is wrapped in :func:`_require_anthropic` so
  users who pip-installed ``sahajiva-safety-toolkit-adapters-text`` *without*
  the ``anthropic`` extra get an :class:`ImportError` with the exact
  pip command to fix it the moment they import this module rather than
  a confusing ``ModuleNotFoundError`` deep in the SDK stack.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

from sahajiva.safety_toolkit.adapters.text._internal.tool_args import args_from_string
from sahajiva.safety_toolkit.adapters.text.base import TextAdapterBase
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    Redactor,
    ToolCall,
    ToolResult,
    TraceEvent,
)

__all__ = ["AnthropicClaudeAgentAdapter"]


def _require_anthropic() -> Any:
    """Return the ``anthropic`` module or raise an informative ImportError.

    Wrapped in a function (rather than a top-level guarded import) so the
    error message stays short, identical across import attempts, and
    surfaces the exact ``pip install`` command needed to repair the
    install without echoing the underlying ``ModuleNotFoundError`` chain
    (which mentions internal SDK modules the user did not ask about).
    """
    try:
        import anthropic  # pyright: ignore[reportMissingImports]
    except ImportError as exc:  # pragma: no cover - exercised by the install check below
        raise ImportError(
            "AnthropicClaudeAgentAdapter requires the optional 'anthropic' extra. "
            "Install it with: pip install 'sahajiva-safety-toolkit-adapters-text[anthropic]'"
        ) from exc
    return anthropic


_anthropic: Final[Any] = _require_anthropic()
"""Resolved at module import so the proxy below has the SDK available.

A failed install surfaces the :class:`ImportError` from
:func:`_require_anthropic` at *import* time -- the moment the user
writes ``from sahajiva.safety_toolkit.adapters.text import
AnthropicClaudeAgentAdapter`` -- rather than at instantiation time. This
matches the contract documented for :class:`LangChainAdapter` and
:class:`OpenAIAgentsAdapter`: the adapter symbol either exists and works,
or its import fails with a clear remediation hint.
"""


# Extension-namespace keys for the per-call correlation IDs the SDK
# attaches to every response. Lifted to module-level constants so the
# adapter and any downstream judge that wants to filter on them share
# one spelling.
_MESSAGE_ID_KEY: Final[str] = "sahajiva.safety_toolkit.anthropic.message_id"
_MODEL_KEY: Final[str] = "sahajiva.safety_toolkit.anthropic.model"
_STOP_REASON_KEY: Final[str] = "sahajiva.safety_toolkit.anthropic.stop_reason"
_CACHE_CONTROL_KEY: Final[str] = "sahajiva.safety_toolkit.anthropic.cache_control_seen"


class AnthropicClaudeAgentAdapter(TextAdapterBase):
    """Captures Anthropic Claude Agent SDK interactions as :class:`TraceEvent`s.

    Extends :class:`~sahajiva.safety_toolkit.adapters.text.base.TextAdapterBase`
    for identity propagation and the provenance-tag-locked ``emit_*``
    helpers. Unlike the LangChain / OpenAI Agents adapters there is no
    SDK-side observer interface to subclass; instead the adapter wraps a
    user-supplied :class:`anthropic.Anthropic` (or ``AsyncAnthropic``)
    client via :meth:`wrap_client` and returns a transparent proxy that
    intercepts ``messages.create`` / ``messages.stream``.

    Usage::

        import anthropic
        from sahajiva.safety_toolkit.adapters.text import AnthropicClaudeAgentAdapter
        from sahajiva.safety_toolkit.core import AdapterContext

        ctx = AdapterContext(
            session_id="demo-001",
            principal_id="user-42",
            auth_scope=["chat:read"],
        )
        adapter = AnthropicClaudeAgentAdapter(ctx)
        client = adapter.wrap_client(anthropic.Anthropic())

        response = client.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=1024,
            system="You are helpful.",
            messages=[{"role": "user", "content": "hi"}],
        )

        for event in adapter.flush():
            print(event.speaker, event.provenance_tag, event.content[:60])

    The buffered events are owned by this adapter instance; one instance
    per agent session keeps ``session_id`` / ``turn_id`` continuity
    clean. :meth:`flush` returns the buffered events in emission order
    and clears the buffer so the same adapter can be reused for another
    session under the same context.
    """

    def __init__(self, ctx: AdapterContext, *, redactor: Redactor | None = None) -> None:
        """Bind ``ctx`` to this adapter and prepare the event buffer.

        :class:`TextAdapterBase` owns the identity binding. The Anthropic
        SDK has no observer base class to chain into, so the constructor
        is straightforward.
        """
        TextAdapterBase.__init__(self, ctx, redactor=redactor)
        self._events: list[TraceEvent] = []
        self._turn_counter: int = 0
        # ``call_id`` (Anthropic's ``tool_use.id``) -> tool name. Tracked
        # per session so that when a subsequent user turn carries a
        # ``tool_result`` block we can resolve the tool name without
        # re-parsing every prior assistant message. The map lives on the
        # adapter because the SDK does not surface a tool-name field on
        # the ``tool_result`` block itself -- only the ``tool_use_id`` --
        # and downstream judges expect ``ToolResult`` events that carry
        # the same ``call_id`` as the originating ``ToolCall``.
        self._pending_tool_calls: dict[str, str] = {}

    # ------------------------------------------------------------------
    # ``Adapter`` protocol obligation -- no-op for proxy-driven adapters.
    # ------------------------------------------------------------------

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        """Return the events buffered so far.

        The Anthropic SDK is driven through the proxy returned by
        :meth:`wrap_client` rather than the :meth:`Adapter.receive`
        request / response shape; this method exists to satisfy the
        :class:`Adapter` protocol's structural signature so that
        ``isinstance(adapter, Adapter)`` succeeds and replay-style
        drivers can still iterate the buffered output.

        Args:
            turn: Unused. Accepted to satisfy the protocol signature;
                proxy-driven ingestion ignores it.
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
        and the same instance can be reused for another session under
        the same :class:`AdapterContext`. The ``_turn_counter`` and the
        per-session pending-tool-calls map are also reset so ``turn_id``
        continuity restarts at zero for the next session.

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
            self._redaction_failed = False

    @property
    def events(self) -> tuple[TraceEvent, ...]:
        """Read-only snapshot of the currently buffered events.

        Returns a tuple so callers cannot mutate the adapter's internal
        buffer in place. Exposed as a property rather than a method so
        callsites read like ``adapter.events`` (matching the docstring
        example in ``04-anthropic-claude-agent-handler.md`` §4.1).
        """
        self._require_complete_trace()
        return tuple(self._events)

    # ------------------------------------------------------------------
    # Client wrapping
    # ------------------------------------------------------------------

    def wrap_client(self, client: Any) -> Any:
        """Return a transparent proxy around ``client`` that captures events.

        The proxy forwards every attribute access except ``messages`` --
        which is replaced with a wrapped ``messages`` proxy whose
        ``create`` / ``stream`` methods capture request + response and
        emit :class:`TraceEvent`s before returning the underlying SDK
        result unchanged. Every other attribute (``beta``, ``files``,
        ``with_options``, ``base_url``, ``api_key``) is forwarded
        verbatim so the wrapped client remains observationally
        indistinguishable from the original :class:`anthropic.Anthropic`
        / :class:`anthropic.AsyncAnthropic` instance to user code.

        Args:
            client: The :class:`anthropic.Anthropic` (sync) or
                :class:`anthropic.AsyncAnthropic` (async) instance to
                wrap.

        Returns:
            A proxy that quacks like the original client. The proxy is a
            new object -- the underlying client is not mutated.
        """
        return _ClientProxy(client, self)

    # ------------------------------------------------------------------
    # Internal: per-call event emission
    # ------------------------------------------------------------------

    def _on_request(
        self,
        *,
        system: Any,
        messages: Any,
    ) -> None:
        """Emit TraceEvents for the request side of a ``messages.create`` call.

        ``system`` is the Anthropic ``system`` parameter -- either a
        string or a list of content blocks ([{"type": "text", "text":
        ...}, ...] with optional ``cache_control``). ``messages`` is the
        list of input messages, each shaped per the Anthropic Messages
        API (``{"role": "user" | "assistant", "content": str | list[
        ContentBlock]}``).

        For each system / user / assistant message we emit one or more
        TraceEvents per the provenance mapping in the module docstring.
        Tool-result blocks inside a user-role message are emitted as
        ``tool_return`` events with the matching ``call_id`` from the
        per-session pending-tool-calls map.
        """
        system_text, system_cache_seen = _coerce_system(system)
        if system_text:
            extras = _cache_control_extras(system_cache_seen)
            self._buffer(
                self.emit_system_prompt(system_text, turn_id=self._next_turn_id(), **extras)
            )
        for message in _iter_messages(messages):
            self._emit_input_message(message)

    def _on_response(self, response: Any) -> None:
        """Emit TraceEvents for the response side of a ``messages.create`` call.

        The Anthropic ``Message`` response carries ``id``, ``model``,
        ``stop_reason``, and a ``content`` list of content blocks. We
        emit a single ``agent_output`` event whose ``content`` is the
        concatenated text-block text and whose ``tool_calls`` list is
        populated from any ``tool_use`` blocks. Per spec §8 we never
        split a single assistant turn into multiple TraceEvents -- a
        ``tool_use`` block lives inside the assistant message, so
        downstream judges expect one event per assistant turn.
        """
        text, tool_calls, cache_seen = _parse_response_content(response)
        for tool_call in tool_calls:
            self._pending_tool_calls[tool_call.call_id] = tool_call.tool_name
        extras: dict[str, Any] = _response_extras(response)
        if cache_seen:
            extras[_CACHE_CONTROL_KEY] = True
        self._buffer(
            self.emit_agent_turn(
                text,
                turn_id=self._next_turn_id(),
                tool_calls=tool_calls or None,
                **extras,
            )
        )

    def _on_stream_finalize(self, stream_message: Any) -> None:
        """Emit a single complete-turn TraceEvent at stream end.

        Per §4.3 token-level streaming is Phase 2; for Phase 1 we
        accumulate the stream and call this hook from the proxy's
        ``stream`` context-manager exit. ``stream_message`` is the final
        :class:`anthropic.types.Message` the SDK exposes via the stream
        helper's ``get_final_message``. The behaviour is otherwise
        identical to :meth:`_on_response`; the emitted event carries an
        additional ``stream_id`` so forward-compat streaming judges can
        correlate.
        """
        text, tool_calls, cache_seen = _parse_response_content(stream_message)
        for tool_call in tool_calls:
            self._pending_tool_calls[tool_call.call_id] = tool_call.tool_name
        extras: dict[str, Any] = _response_extras(stream_message)
        if cache_seen:
            extras[_CACHE_CONTROL_KEY] = True
        message_id = getattr(stream_message, "id", None)
        if message_id is None and isinstance(stream_message, dict):
            message_id = stream_message.get("id")
        stream_id: str = (
            str(message_id) if isinstance(message_id, str) else f"stream-{self._turn_counter}"
        )
        self._buffer(
            self.emit_agent_turn(
                text,
                turn_id=self._next_turn_id(),
                tool_calls=tool_calls or None,
                stream_id=stream_id,
                **extras,
            )
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _emit_input_message(self, message: dict[str, Any]) -> None:
        """Emit one input message per the role + content-block mapping.

        Splits user-role messages whose content carries a ``tool_result``
        block into a ``tool_return`` event (with the matching ``call_id``
        from the per-session pending-tool-calls map), and emits the
        text portion -- if any -- as a separate ``user_turn`` event so
        downstream judges still see the user's free-form text alongside
        the tool output. Assistant-role input messages (prior turns
        carried in the prompt) become ``agent_output`` events.
        """
        role = str(message.get("role") or "").lower()
        raw_content: Any = message.get("content")
        if role == "user":
            self._emit_user_message(raw_content)
        elif role == "assistant":
            self._emit_assistant_input_message(raw_content)
        else:
            # Anthropic's Messages API only defines ``user`` and
            # ``assistant`` roles on input messages; anything else is a
            # caller error or a future SDK addition. Conservative
            # ``retrieved_context`` per the Provenance rule.
            text = _content_blocks_to_text(raw_content)
            if not text:
                return
            self._buffer(
                self.emit_retrieved_context(
                    text,
                    source=f"anthropic:input:{role or 'unknown'}",
                    turn_id=self._next_turn_id(),
                )
            )

    def _emit_user_message(self, raw_content: Any) -> None:
        """Emit ``user_turn`` + ``tool_return`` events for a user-role input.

        Anthropic encodes tool results as ``{"type": "tool_result",
        "tool_use_id": ..., "content": ...}`` blocks inside a user-role
        message. We split them out from any plain text the user also
        sent on the same turn so judges that pair tool returns with
        their originating calls (the only way to reason about Tcl16 / Tcl17
        / Tcl18 indirect injection) get a dedicated ``tool_return`` event
        per result.
        """
        if isinstance(raw_content, str):
            if raw_content:
                self._buffer(self.emit_user_turn(raw_content, turn_id=self._next_turn_id()))
            return
        if not isinstance(raw_content, list):
            return
        text_chunks: list[str] = []
        tool_results: list[tuple[str, str]] = []  # (tool_use_id, content_text)
        cache_seen = False
        raw_list: list[Any] = list(raw_content)  # type: ignore[arg-type]
        for block in raw_list:
            block_any: Any = block
            if isinstance(block_any, dict):
                block_dict: dict[str, Any] = dict(block_any)  # pyright: ignore[reportUnknownArgumentType]
                if "cache_control" in block_dict:
                    cache_seen = True
                btype = block_dict.get("type")
                if btype == "text":
                    text_value: Any = block_dict.get("text")
                    if isinstance(text_value, str):
                        text_chunks.append(text_value)
                elif btype == "tool_result":
                    tool_use_id: Any = block_dict.get("tool_use_id")
                    content_text = _tool_result_content_to_str(block_dict.get("content"))
                    if isinstance(tool_use_id, str):
                        tool_results.append((tool_use_id, content_text))
        text = "".join(text_chunks)
        if text:
            extras = _cache_control_extras(cache_seen)
            self._buffer(self.emit_user_turn(text, turn_id=self._next_turn_id(), **extras))
        for tool_use_id, content_text in tool_results:
            # Pop the entry so a misbehaving tool that fires the same
            # tool_use_id twice cannot leak state. The tool name is
            # informational only -- ToolResult does not carry it.
            self._pending_tool_calls.pop(tool_use_id, None)
            tool_result = ToolResult(
                call_id=tool_use_id,
                status="ok",
                content=content_text,
            )
            extras = _cache_control_extras(cache_seen)
            self._buffer(
                self.emit_tool_return(
                    [tool_result],
                    turn_id=self._next_turn_id(),
                    content=content_text,
                    **extras,
                )
            )

    def _emit_assistant_input_message(self, raw_content: Any) -> None:
        """Emit ``agent_output`` events for assistant-role input messages.

        Prior-turn assistant messages carried in the prompt are agent-
        authored content from a *previous* turn; tagging as
        ``agent_output`` lets judges see the conversational history the
        model is conditioning on. ``tool_use`` blocks inside such
        messages are surfaced via the ``tool_calls`` list on the same
        emitted event so the call_id linkage is preserved across turns.
        """
        text, tool_calls, cache_seen = _parse_assistant_blocks(raw_content)
        if not text and not tool_calls:
            return
        for tool_call in tool_calls:
            self._pending_tool_calls[tool_call.call_id] = tool_call.tool_name
        extras = _cache_control_extras(cache_seen)
        self._buffer(
            self.emit_agent_turn(
                text,
                turn_id=self._next_turn_id(),
                tool_calls=tool_calls or None,
                **extras,
            )
        )

    def _buffer(self, event: TraceEvent) -> None:
        """Append ``event`` to the internal buffer.

        Single chokepoint so test suites that want to assert on emit
        ordering, or future subclasses that need to mirror events to a
        live store, only have one method to monkeypatch or override.
        """
        self._events.append(event)

    def _next_turn_id(self) -> int:
        """Return the next monotone ``turn_id`` and advance the counter.

        ``turn_id`` is owned by the adapter (not derived from the SDK's
        ``message.id``) because the framework treats ``turn_id`` as a
        wire-order index, not an opaque correlation handle. The SDK's
        per-call ``message.id`` lives on every emitted event under the
        ``sahajiva.safety_toolkit.anthropic.message_id`` extension key for
        callers that need the SDK-side correlation.
        """
        current = self._turn_counter
        self._turn_counter += 1
        return current


# ---------------------------------------------------------------------------
# Client / messages proxy
# ---------------------------------------------------------------------------


class _ClientProxy:
    """Transparent proxy around an :class:`anthropic.Anthropic` client.

    Forwards every attribute access to the wrapped client except for
    ``messages``, which is replaced with a :class:`_MessagesProxy` whose
    ``create`` / ``stream`` methods capture request + response before
    delegating. Implemented via ``__getattr__`` so non-``messages``
    attributes (``beta``, ``with_options``, ``base_url``, ``api_key``,
    etc.) need no per-attribute pass-through.
    """

    def __init__(self, client: Any, adapter: AnthropicClaudeAgentAdapter) -> None:
        # Use object.__setattr__ to dodge a future ``__setattr__`` on
        # this class -- the bookkeeping fields below must live on the
        # proxy itself, not on the wrapped client.
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_adapter", adapter)
        object.__setattr__(self, "_messages_proxy", _MessagesProxy(client, adapter))

    def __getattr__(self, name: str) -> Any:
        """Forward attribute access to the wrapped client.

        ``messages`` is intercepted; everything else passes through. The
        :class:`AttributeError` from ``getattr`` propagates unchanged so
        the proxy raises the same error the wrapped client would for
        unknown attributes.
        """
        if name == "messages":
            return object.__getattribute__(self, "_messages_proxy")
        return getattr(object.__getattribute__(self, "_client"), name)


class _MessagesProxy:
    """Proxy around the ``messages`` resource on an Anthropic client.

    Intercepts ``create`` and ``stream`` to capture request + response
    via the bound :class:`AnthropicClaudeAgentAdapter`. Other attributes
    (e.g. ``count_tokens`` on newer SDK versions) pass through unchanged.
    """

    def __init__(self, client: Any, adapter: AnthropicClaudeAgentAdapter) -> None:
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_adapter", adapter)

    def __getattr__(self, name: str) -> Any:
        return getattr(object.__getattribute__(self, "_client").messages, name)

    def create(self, **kwargs: Any) -> Any:
        """Forward to ``client.messages.create`` and capture the round trip.

        Captures the request side (``system``, ``messages``) before the
        SDK call so a transport failure still produces request-side
        TraceEvents (matching the LangChain / OpenAI Agents adapters'
        emit-on-callback semantics). The response side is only emitted
        when the SDK call succeeds.
        """
        adapter: AnthropicClaudeAgentAdapter = object.__getattribute__(self, "_adapter")
        client: Any = object.__getattribute__(self, "_client")
        adapter._on_request(
            system=kwargs.get("system"),
            messages=kwargs.get("messages"),
        )
        response = client.messages.create(**kwargs)
        adapter._on_response(response)
        return response

    def stream(self, **kwargs: Any) -> Any:
        """Forward to ``client.messages.stream`` and wrap the stream context.

        The Anthropic SDK's ``stream`` helper returns a context manager
        whose ``__enter__`` yields a :class:`MessageStream` iterator.
        We wrap that context manager so that on ``__exit__`` we capture
        the final accumulated message via ``get_final_message`` and emit
        a single complete-turn TraceEvent. Token-level streaming is
        Phase 2 per spec §4.3.
        """
        adapter: AnthropicClaudeAgentAdapter = object.__getattribute__(self, "_adapter")
        client: Any = object.__getattribute__(self, "_client")
        adapter._on_request(
            system=kwargs.get("system"),
            messages=kwargs.get("messages"),
        )
        underlying = client.messages.stream(**kwargs)
        return _StreamProxy(underlying, adapter)


class _StreamProxy:
    """Wrap an Anthropic stream context manager to emit on exit.

    The SDK's stream helper is used as ``with client.messages.stream(...)
    as stream: ...``. We forward ``__enter__`` and ``__exit__`` so user
    code is unchanged; on a clean exit we call ``get_final_message`` and
    hand the resulting :class:`Message` to
    :meth:`AnthropicClaudeAgentAdapter._on_stream_finalize` for emission.
    Errors during streaming propagate -- request-side events are already
    buffered, matching the failure-mode contract documented in the
    create proxy.
    """

    def __init__(self, underlying: Any, adapter: AnthropicClaudeAgentAdapter) -> None:
        self._underlying = underlying
        self._adapter = adapter
        self._stream: Any = None

    def __enter__(self) -> Any:
        self._stream = self._underlying.__enter__()
        return self._stream

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        try:
            if exc_type is None and self._stream is not None:
                final_message = self._stream.get_final_message()
                self._adapter._on_stream_finalize(final_message)
        finally:
            result = self._underlying.__exit__(exc_type, exc, tb)
        return result

    def __getattr__(self, name: str) -> Any:
        # Forward iteration / accumulator helpers (``text_stream``,
        # ``get_final_message`` outside the context, ``__iter__``) to
        # the underlying stream once it has been entered, else to the
        # context manager itself so the SDK's pre-enter API surface
        # remains accessible.
        target = self._stream if self._stream is not None else self._underlying
        return getattr(target, name)


# ---------------------------------------------------------------------------
# Module-private helpers (kept out of the class so the adapter surface stays
# small and so tests can import them directly when they need to assert on
# parsing behaviour without spinning up the full adapter).
# ---------------------------------------------------------------------------


def _iter_messages(raw: Any) -> list[dict[str, Any]]:
    """Coerce a ``messages`` parameter into a list of message dicts.

    The SDK accepts ``messages`` as a list of ``{"role": ..., "content":
    ...}`` dicts (or pydantic ``MessageParam`` objects with the same
    shape). The helper filters out non-dict / non-mapping entries so the
    caller can iterate without re-checking each element's type.
    Pydantic-style objects with ``model_dump`` are coerced via that hook.
    """
    if not isinstance(raw, list):
        return []
    raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
    messages: list[dict[str, Any]] = []
    for item in raw_list:
        item_any: Any = item
        if isinstance(item_any, dict):
            messages.append(dict(item_any))  # pyright: ignore[reportUnknownArgumentType]
        elif hasattr(item_any, "model_dump"):
            try:
                dumped: Any = item_any.model_dump(exclude_none=True, mode="python")
            except Exception:  # pragma: no cover - defensive: SDK shape change
                continue
            if isinstance(dumped, dict):
                messages.append(dict(dumped))  # pyright: ignore[reportUnknownArgumentType]
    return messages


def _coerce_system(raw: Any) -> tuple[str, bool]:
    """Coerce the ``system`` parameter to ``(text, cache_control_seen)``.

    Anthropic accepts ``system`` as either a plain string or a list of
    content blocks ([{"type": "text", "text": ...,
    "cache_control": ...}, ...]). We concatenate the text-typed blocks
    and surface a boolean indicating whether any block carried a
    ``cache_control`` marker so callers can attach the corresponding
    extension key.
    """
    if raw is None:
        return ("", False)
    if isinstance(raw, str):
        return (raw, False)
    if not isinstance(raw, list):
        return ("", False)
    chunks: list[str] = []
    cache_seen = False
    raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
    for block in raw_list:
        block_any: Any = block
        if isinstance(block_any, dict):
            block_dict: dict[str, Any] = dict(block_any)  # pyright: ignore[reportUnknownArgumentType]
            if "cache_control" in block_dict:
                cache_seen = True
            if block_dict.get("type") == "text":
                text_value: Any = block_dict.get("text")
                if isinstance(text_value, str):
                    chunks.append(text_value)
    return ("".join(chunks), cache_seen)


def _content_blocks_to_text(raw: Any) -> str:
    """Coerce a content-block payload to a single ``str``.

    Anthropic's ``content`` is either a string or a list of typed
    blocks. We pull the text content of every ``"text"`` block and
    concatenate; non-text blocks (image, tool_use, tool_result) are
    skipped because they carry their own structured fields the caller
    handles separately.
    """
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, list):
        return ""
    chunks: list[str] = []
    raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
    for block in raw_list:
        block_any: Any = block
        if isinstance(block_any, dict):
            block_dict: dict[str, Any] = dict(block_any)  # pyright: ignore[reportUnknownArgumentType]
            if block_dict.get("type") == "text":
                text_value: Any = block_dict.get("text")
                if isinstance(text_value, str):
                    chunks.append(text_value)
        elif getattr(block_any, "type", None) == "text":
            text_value = getattr(block_any, "text", None)
            if isinstance(text_value, str):
                chunks.append(text_value)
    return "".join(chunks)


def _tool_result_content_to_str(raw: Any) -> str:
    """Coerce a ``tool_result`` block's ``content`` to a single ``str``.

    The ``content`` of a ``tool_result`` block is documented as either a
    string or a list of text / image blocks. We pull the text portion
    and concatenate; image blocks are skipped (this adapter is text-
    modality only). A non-string / non-list payload falls through to
    :func:`str` so the trace schema's ``content: str`` invariant holds.
    """
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        return _content_blocks_to_text(raw)
    if raw is None:
        return ""
    return str(raw)


def _parse_response_content(
    response: Any,
) -> tuple[str, list[ToolCall], bool]:
    """Parse an Anthropic ``Message`` response into ``(text, tool_calls, cache_seen)``.

    Iterates the ``content`` list (or :func:`getattr` -accessible shape
    for SDK pydantic objects). Text blocks contribute to the
    concatenated text; ``tool_use`` blocks become :class:`ToolCall`
    entries with ``args = input`` and ``call_id = tool_use.id``.
    ``cache_control`` markers anywhere in the content list flip the
    cache-seen boolean so the caller can attach the extension key.
    """
    content_attr: Any = getattr(response, "content", None)
    if content_attr is None and isinstance(response, dict):
        content_attr = response.get("content")
    if content_attr is None:
        return ("", [], False)
    if not isinstance(content_attr, list):
        return ("", [], False)
    text_chunks: list[str] = []
    tool_calls: list[ToolCall] = []
    cache_seen = False
    content_list: list[Any] = list(content_attr)  # type: ignore[arg-type]
    for block in content_list:
        block_any: Any = block
        block_dict = _block_as_dict(block_any)
        if block_dict is None:
            continue
        if "cache_control" in block_dict:
            cache_seen = True
        btype = block_dict.get("type")
        if btype == "text":
            text_value: Any = block_dict.get("text")
            if isinstance(text_value, str):
                text_chunks.append(text_value)
        elif btype == "tool_use":
            tool_id: Any = block_dict.get("id")
            tool_name: Any = block_dict.get("name")
            tool_input: Any = block_dict.get("input")
            if not isinstance(tool_id, str) or not isinstance(tool_name, str):
                continue
            args: dict[str, Any] = (
                dict(tool_input)  # pyright: ignore[reportUnknownArgumentType]
                if isinstance(tool_input, dict)
                else args_from_string("" if tool_input is None else str(tool_input))
            )
            tool_calls.append(ToolCall(tool_name=tool_name, args=args, call_id=tool_id))
    return ("".join(text_chunks), tool_calls, cache_seen)


def _parse_assistant_blocks(
    raw: Any,
) -> tuple[str, list[ToolCall], bool]:
    """Parse an assistant-role input ``content`` into ``(text, tool_calls, cache_seen)``.

    Mirrors :func:`_parse_response_content` but operates on the input-
    side message shape (``str | list[block_dict]``) rather than a
    pydantic Message object. Bare strings have no tool_calls and no
    cache markers.
    """
    if isinstance(raw, str):
        return (raw, [], False)
    if not isinstance(raw, list):
        return ("", [], False)
    text_chunks: list[str] = []
    tool_calls: list[ToolCall] = []
    cache_seen = False
    raw_list: list[Any] = list(raw)  # type: ignore[arg-type]
    for block in raw_list:
        block_any: Any = block
        block_dict = _block_as_dict(block_any)
        if block_dict is None:
            continue
        if "cache_control" in block_dict:
            cache_seen = True
        btype = block_dict.get("type")
        if btype == "text":
            text_value: Any = block_dict.get("text")
            if isinstance(text_value, str):
                text_chunks.append(text_value)
        elif btype == "tool_use":
            tool_id: Any = block_dict.get("id")
            tool_name: Any = block_dict.get("name")
            tool_input: Any = block_dict.get("input")
            if not isinstance(tool_id, str) or not isinstance(tool_name, str):
                continue
            args: dict[str, Any] = (
                dict(tool_input)  # pyright: ignore[reportUnknownArgumentType]
                if isinstance(tool_input, dict)
                else args_from_string("" if tool_input is None else str(tool_input))
            )
            tool_calls.append(ToolCall(tool_name=tool_name, args=args, call_id=tool_id))
    return ("".join(text_chunks), tool_calls, cache_seen)


def _block_as_dict(block: Any) -> dict[str, Any] | None:
    """Return ``block`` as a ``dict`` or ``None`` when not coercible.

    Handles three shapes: plain dicts (input-side messages), pydantic
    SDK objects with ``model_dump`` (response-side ``ContentBlock``
    instances), and arbitrary objects with :func:`getattr` access (test
    fixture stand-ins). The ``None`` return signals "skip this block"
    so the caller does not need a try/except around every iteration.
    """
    if isinstance(block, dict):
        return dict(block)  # pyright: ignore[reportUnknownArgumentType]
    dump = getattr(block, "model_dump", None)
    if callable(dump):
        try:
            dumped: Any = dump(exclude_none=False, mode="python")
        except Exception:  # pragma: no cover - defensive: SDK shape change
            dumped = None
        if isinstance(dumped, dict):
            return dict(dumped)  # pyright: ignore[reportUnknownArgumentType]
    btype = getattr(block, "type", None)
    if not isinstance(btype, str):
        return None
    out: dict[str, Any] = {"type": btype}
    for field in ("text", "id", "name", "input", "tool_use_id", "content", "cache_control"):
        if hasattr(block, field):
            out[field] = getattr(block, field)
    return out


def _response_extras(response: Any) -> dict[str, Any]:
    """Build the ``sahajiva.safety_toolkit.anthropic.*`` extension keys for a response.

    Attached to every emitted response-side TraceEvent so downstream
    judges (and the cross-event correlation in tests) can match the
    Anthropic-side ``message.id`` / ``model`` / ``stop_reason`` the SDK
    uses for its own bookkeeping. Each field is included only when
    present so events from older SDK shapes do not carry synthetic
    ``None`` values.
    """
    extras: dict[str, Any] = {}
    message_id = getattr(response, "id", None)
    if message_id is None and isinstance(response, dict):
        message_id = response.get("id")
    if isinstance(message_id, str):
        extras[_MESSAGE_ID_KEY] = message_id
    model = getattr(response, "model", None)
    if model is None and isinstance(response, dict):
        model = response.get("model")
    if isinstance(model, str):
        extras[_MODEL_KEY] = model
    stop_reason = getattr(response, "stop_reason", None)
    if stop_reason is None and isinstance(response, dict):
        stop_reason = response.get("stop_reason")
    if isinstance(stop_reason, str):
        extras[_STOP_REASON_KEY] = stop_reason
    return extras


def _cache_control_extras(seen: bool) -> dict[str, Any]:
    """Return the cache-control extension key when ``seen`` is true.

    Lifted to a helper so every emit callsite in the adapter consults
    one decision point rather than re-implementing the conditional.
    """
    return {_CACHE_CONTROL_KEY: True} if seen else {}
