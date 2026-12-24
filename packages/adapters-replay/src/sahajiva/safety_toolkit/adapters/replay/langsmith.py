# SPDX-License-Identifier: Apache-2.0

"""LangSmith run-tree replay adapter.

This module ships :class:`LangSmithReplayer` -- the replay-side counterpart
to ``adapters-text``'s ``LangChainAdapter``. Where the LangChain callback
adapter records *live* lifecycle events from a running agent, this replayer
ingests *recorded* LangSmith traces (a tree of ``Run`` records pulled from
``langsmith.Client.list_runs`` or a JSON/JSONL export) and converts each
node into one or more :class:`TraceEvent`s in the framework's standard
schema.

LangSmith ``Run`` schema (the inputs this module accepts):

* ``id`` -- per-run identifier (UUID).
* ``name`` -- human-readable label set by the LangChain wrapper.
* ``run_type`` -- the discriminator; one of ``"chain"`` / ``"llm"`` /
  ``"tool"`` / ``"prompt"`` / ``"retriever"`` (plus a few less-common
  values like ``"parser"`` we treat as no-op chains).
* ``inputs`` / ``outputs`` -- payload-shape varies per ``run_type`` (see
  the dispatch table in :meth:`LangSmithReplayer._convert_run`).
* ``start_time`` / ``end_time`` -- ISO-8601 datetimes. ``start_time`` is
  used for the emitted :class:`TraceEvent`'s ``timestamp``.
* ``parent_run_id`` -- parent in the run tree; ``None`` at the root.
* ``child_runs`` -- list of nested ``Run``s flattened in depth-first
  order during replay so sibling order is preserved.
* ``extra`` -- free-form vendor metadata (model config, tags, ...).
* ``tags`` -- list of string tags LangSmith / LangChain attach.
* ``trace_id`` / ``session_name`` -- correlation handles for the wider
  trace; ``trace_id`` becomes the ``session_id`` when present, otherwise
  the root run's ``id`` is used.
* ``error`` -- error message + stacktrace when the run failed.
* ``total_tokens`` / ``prompt_tokens`` / ``completion_tokens`` -- token
  accounting LangSmith records that the framework schema does not yet
  represent; emitted as :class:`SchemaDowngradeWarning` per the
  schema-extension policy (see ``2026-05-14-schema-extension-policy.md``).

Run-type -> TraceEvent dispatch (mirrors the table in
``02-langsmith-replayer.md`` §4.2 and the user-facing task description
verbatim):

==============  ========================  ====================================
``run_type``    Emit per Run              ``provenance_tag``
==============  ========================  ====================================
``"prompt"``    one per inputs.message    ``"system_prompt"`` / ``"user_turn"``
``"llm"``       one (final agent reply)   ``"agent_output"``
``"tool"``      two (call + return)       ``"tool_call"`` then ``"tool_return"``
``"retriever"`` one per output document   ``"retrieved_context"``
``"chain"``     none (passthrough)        n/a
==============  ========================  ====================================

Vendor-side correlation IDs (``run_id``, ``parent_run_id``, ``run_type``,
``tags``) are attached as ``sahajiva.safety_toolkit.langsmith.*`` extension keys
on every emitted event so downstream judges can re-correlate against the
original LangSmith run without parsing the rendered text.

LangSmith identity / authorisation defaulting:

LangSmith does not natively expose ``principal_id``, ``auth_scope``, or
``tenant_id`` on its Run records. Per ``overview.md`` §10 (PII in replayed
corpora) and the spec's downgrade rule, the replayer fills these with the
:class:`~sahajiva.safety_toolkit.adapters.replay.base.ReplayAdapterBase`-level
defaults and emits one :class:`SchemaDowngradeWarning` per
:meth:`replay` invocation noting the missing identity columns so callers
know the audit lineage on these events is best-effort -- not silently
sourced from a real authentication boundary.

Module-level dependency policy:

The optional ``langsmith>=0.2`` SDK is *only* needed when the caller
hands a ``langsmith.schemas.Run`` instance or a ``run_id`` string that
the replayer must resolve via a live client. Dict-shaped Run records and
JSON/JSONL exports flow without any LangSmith install. The lazy import
mirrors :mod:`sahajiva.safety_toolkit.adapters.text.langchain` -- the
``ImportError`` is deferred until the moment a caller actually asks for
the SDK so users on the dict-only path do not need the extra installed.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Final, cast

from sahajiva.safety_toolkit.adapters.replay._internal.tool_args import args_from_string
from sahajiva.safety_toolkit.adapters.replay.base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import Redactor, TraceEvent

if TYPE_CHECKING:
    # Only imported for type checkers so dict-only callers do not require
    # the optional ``langsmith`` extra at runtime. Pyright runs strict on
    # this package in CI under ``--extra langsmith``, so the import
    # resolves; for type-check runs that skip the extra (the local
    # development default) the ``# pyright: ignore`` covers the
    # missing-import path. Either way the symbol is only referenced in
    # type annotations -- never touched at runtime on the dict-only path.
    from langsmith import (  # pyright: ignore[reportMissingImports]
        Client as _LangSmithClient,
    )


__all__ = ["LangSmithReplayer"]


# Default identity / scenario tokens for replayed runs. LangSmith does not
# carry framework-side identity on its Run records; these defaults are the
# best-effort fallbacks that let an audit proceed without forcing every
# corpus to back-fill columns the replay source never had. The
# ``_DOWNGRADE_IDENTITY_FIELDS`` set is the canonical list of fields the
# replayer warns about on every :meth:`replay` call so callers know the
# emitted events do not carry source-supplied identity.
_DEFAULT_SCENARIO_ID: Final[str] = "langsmith-replay"
_DEFAULT_PRINCIPAL_ID: Final[str] = "unknown-replayed"
_DOWNGRADE_IDENTITY_FIELDS: Final[tuple[str, ...]] = (
    "principal_id",
    "auth_scope",
    "tenant_id",
)

# Run-level fields the framework's TraceEvent cannot represent. Each
# triggers exactly one :class:`SchemaDowngradeWarning` per Run that
# carries it, surfaced via :meth:`ReplayAdapterBase._emit_downgrade`.
_UNMAPPABLE_RUN_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "total_tokens",
        "prompt_tokens",
        "completion_tokens",
        "input_token_count",
        "output_token_count",
        "error_stacktrace",
    }
)


class LangSmithReplayer(ReplayAdapterBase):
    """Replay LangSmith ``Run`` trees as :class:`TraceEvent`s.

    Construct once per replay batch, then call :meth:`replay` with any of
    the accepted source shapes (a dict, a list of dicts, a path to a
    JSON/JSONL export, a ``langsmith.schemas.Run`` object, or a
    ``run_id`` string when a ``langsmith.Client`` is bound at construction
    time). The replayer walks the run tree depth-first, preserving sibling
    order, and yields one or more :class:`TraceEvent`s per node according
    to the run-type dispatch in this module's docstring.

    The optional ``langsmith>=0.2`` SDK is only required when the caller
    hands a real ``Run`` object or a ``run_id`` string that needs live
    resolution. Dict-shaped sources do not load the SDK at all, so users
    auditing exported corpora can install
    ``sahajiva-safety-toolkit-adapters-replay`` *without* the ``[langsmith]``
    extra.

    Args:
        vendor: Vendor-namespace token used as the second segment of every
            ``sahajiva.safety_toolkit.<vendor>.<field>`` extension key the helper
            emits. Defaults to ``"langsmith"``; overrideable so a vendor
            fork (a custom hosted LangSmith mirror) can carry its own
            namespace token without subclassing.
        client: Optional ``langsmith.Client`` instance. Required when a
            caller passes a ``run_id`` string to :meth:`replay`; ignored
            otherwise. Held by reference (no ownership transfer); the
            caller is responsible for client lifecycle.
        redactor: Optional :class:`~sahajiva.safety_toolkit.core.Redactor`; see
            :class:`ReplayAdapterBase`.
    """

    vendor_namespace: ClassVar[str] = "langsmith"

    def __init__(
        self,
        *,
        vendor: str = "langsmith",
        client: _LangSmithClient | None = None,  # pyright: ignore[reportUnknownParameterType]
        redactor: Redactor | None = None,
    ) -> None:
        super().__init__(redactor=redactor)
        # ``vendor_namespace`` is a ``ClassVar[str]`` on
        # :class:`ReplayAdapterBase`, but per-instance overrides are
        # useful for vendor forks that need to carry their own namespace
        # token without subclassing. ``object.__setattr__`` lets the
        # per-instance value shadow the class default for the rest of
        # this object's lifetime without mutating the class attribute
        # (which other instances rely on) and without tripping pyright's
        # ClassVar-on-instance check.
        object.__setattr__(self, "vendor_namespace", vendor)
        self._client: _LangSmithClient | None = client

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def replay(self, source: Any) -> Iterator[TraceEvent]:
        """Yield one or more :class:`TraceEvent`s per Run in ``source``.

        Accepted ``source`` shapes:

        * ``dict`` (or any :class:`Mapping`) -- a single Run already
          parsed into a dict, exactly as ``Run.dict()`` would emit it.
          Child runs land under the ``"child_runs"`` key.
        * ``list[dict]`` -- a sequence of independent Run dicts (each
          treated as the root of its own subtree). Run trees in the same
          list are emitted in input order; siblings within a tree are
          emitted in depth-first child order.
        * ``str`` or :class:`pathlib.Path` -- a path to a JSON or JSONL
          export. ``.jsonl`` files are parsed line-by-line (one Run per
          line); other suffixes are parsed as a single JSON document
          (which may itself be a single Run dict or a list of Run dicts).
        * ``langsmith.schemas.Run`` -- a real ``Run`` object pulled via
          the LangSmith SDK; converted to a dict via ``Run.dict()``.
        * ``str`` that is *not* a path on disk -- treated as a
          ``run_id`` and resolved through :attr:`_client.read_run`.
          Requires the optional ``langsmith`` extra and a non-``None``
          client at construction time.

        Yields:
            TraceEvent: One event per Run leaf, with vendor extras
            attached under ``sahajiva.safety_toolkit.langsmith.*``. The
            ``session_id`` is the LangSmith ``trace_id`` when present
            and otherwise the root run's ``id``; the ``turn_id`` is a
            zero-based monotone counter assigned in DFS order across the
            whole replay invocation.

        Raises:
            ImportError: When the caller passes a ``run_id`` string and
                the optional ``langsmith`` extra is not installed.
            ValueError: When the caller passes a ``run_id`` string with
                no client bound, or a path that does not exist.
        """
        # Identity-downgrade warnings fire once per replay() invocation
        # rather than once per emitted event so the noise stays
        # proportional to the number of source corpora, not to the total
        # event count. The warning message names every missing field so a
        # single ``warnings.catch_warnings`` capture surfaces the full
        # set without parsing structured details.
        self._warn_identity_downgrade()

        runs = list(self._normalise_source(source))
        # ``turn_id`` is owned by this replay invocation -- one monotone
        # counter across every emitted event regardless of which Run in
        # the tree produced it. LangSmith's per-run ``dotted_order`` is
        # not exposed on every Run shape, so we re-derive ordering from
        # the depth-first walk below.
        turn_counter = 0
        # The root Run drives ``session_id`` for every event in the
        # tree. Once chosen, the value is immutable for the rest of this
        # replay() so siblings and descendants share it.
        for root in runs:
            session_id = self._derive_session_id(root)
            for run in self._walk_runs(root):
                for event in self._convert_run(run, session_id=session_id, turn_id=turn_counter):
                    turn_counter += 1
                    yield event

    # ------------------------------------------------------------------
    # Source normalisation
    # ------------------------------------------------------------------

    def _normalise_source(self, source: Any) -> Iterable[Mapping[str, Any]]:
        """Coerce any accepted ``source`` shape to an iterable of Run dicts.

        Each accepted shape (dict, list, path, ``Run`` instance, or
        ``run_id`` string) is mapped to the same canonical iterator of
        Run dicts so :meth:`replay` only deals with one input shape.
        """
        if isinstance(source, Mapping):
            return [dict(source)]
        if isinstance(source, list):
            return [dict(item) for item in source if isinstance(item, Mapping)]
        if isinstance(source, Path):
            return self._load_path(source)
        if isinstance(source, str):
            # Dual-use: filesystem path *or* LangSmith run_id. Filesystem
            # is checked first so a path that happens to look like a UUID
            # still loads from disk.
            candidate = Path(source)
            if candidate.exists():
                return self._load_path(candidate)
            return [self._fetch_run_by_id(source)]
        # Real ``langsmith.schemas.Run`` instance -- duck-type via the
        # ``dict()`` method LangSmith Run objects expose. ``model_dump``
        # is preferred when present (LangSmith pydantic-v2 builds).
        if hasattr(source, "model_dump"):
            return [source.model_dump()]
        if hasattr(source, "dict"):
            return [source.dict()]
        raise ValueError(
            f"Unsupported source for LangSmithReplayer.replay: {type(source).__name__}"
        )

    def _load_path(self, path: Path) -> list[Mapping[str, Any]]:
        """Parse a JSON / JSONL export into a list of Run dicts."""
        if not path.exists():
            raise ValueError(f"LangSmith export path does not exist: {path}")
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            # JSONL: one Run per line. Blank lines are tolerated so
            # exports that end with a trailing newline parse cleanly.
            runs: list[Mapping[str, Any]] = []
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                parsed: Any = json.loads(stripped)
                if isinstance(parsed, Mapping):
                    runs.append(dict(parsed))
            return runs
        parsed_doc: Any = json.loads(text)
        if isinstance(parsed_doc, Mapping):
            return [dict(parsed_doc)]
        if isinstance(parsed_doc, list):
            list_items: list[Any] = parsed_doc
            return [dict(item) for item in list_items if isinstance(item, Mapping)]
        raise ValueError(
            f"LangSmith JSON export at {path} is neither a Run dict nor a list of Run dicts"
        )

    def _fetch_run_by_id(self, run_id: str) -> Mapping[str, Any]:
        """Resolve a ``run_id`` string through the bound LangSmith client.

        Requires the optional ``langsmith`` extra and a client supplied
        at construction time. The returned ``Run`` is normalised to a
        dict the same way an in-memory ``Run`` instance is.
        """
        if self._client is None:
            raise ValueError(
                "LangSmithReplayer.replay was given a run_id string but no client "
                "was bound at construction. Pass a langsmith.Client via "
                "LangSmithReplayer(client=...) or hand a Run dict directly."
            )
        # Probe for the optional ``langsmith`` extra without importing
        # it (we never reach into the SDK ourselves on this path -- the
        # bound ``self._client`` already came from langsmith). A missing
        # extra surfaces an :class:`ImportError` with the exact pip
        # command to fix the install rather than the raw
        # ``ModuleNotFoundError`` chain.
        if find_spec("langsmith") is None:  # pragma: no cover - guarded by the optional extra
            raise ImportError(
                "Resolving a LangSmith run_id requires the optional 'langsmith' extra. "
                "Install it with: pip install 'sahajiva-safety-toolkit-adapters-replay[langsmith]'"
            )
        # Any: older SDKs return pydantic-v1 style objects with only ``dict``.
        run: Any = self._client.read_run(run_id)
        if hasattr(run, "model_dump"):
            return run.model_dump()
        if hasattr(run, "dict"):
            return run.dict()
        raise ValueError(f"LangSmith client returned an unrecognised run object for {run_id!r}")

    # ------------------------------------------------------------------
    # Tree walk
    # ------------------------------------------------------------------

    def _walk_runs(self, run: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
        """Yield ``run`` and every descendant in depth-first sibling order.

        The framework treats trace order as wire order, so the walk
        emits the parent first and then recurses into ``child_runs`` in
        list order. Runs lacking ``child_runs`` (the common leaf case)
        terminate the recursion silently.
        """
        yield run
        children: Any = run.get("child_runs") or []
        if isinstance(children, list):
            for child in children:
                if isinstance(child, Mapping):
                    yield from self._walk_runs(child)

    # ------------------------------------------------------------------
    # Per-run dispatch
    # ------------------------------------------------------------------

    def _convert_run(
        self,
        run: Mapping[str, Any],
        *,
        session_id: str,
        turn_id: int,
    ) -> Iterator[TraceEvent]:
        """Dispatch on ``run_type`` and yield the per-Run :class:`TraceEvent`s.

        See the table in this module's docstring for the run_type ->
        provenance mapping. ``"chain"`` runs and any unknown run_type
        produce no events -- chain spans bracket their children, and
        unrecognised types fall back to no-op so a future LangSmith
        extension that adds a new ``run_type`` does not crash a replay
        until the framework adds first-class handling.
        """
        # Surface unmappable per-Run fields as warnings before we begin
        # mapping. Each lossy field warns exactly once so a Run that
        # carries multiple unmappable accounts (e.g. both
        # ``total_tokens`` and ``error_stacktrace``) still surfaces every
        # one for the operator.
        for field in _UNMAPPABLE_RUN_FIELDS & run.keys():
            self._emit_downgrade(
                field_name=field,
                reason="field is not representable in the current TraceEvent schema",
                raw_record=run,
            )

        run_type = run.get("run_type")
        timestamp = self._coerce_timestamp(run.get("start_time"))
        run_extras = self._build_run_extras(run)

        # Each helper increments ``turn_id`` itself so the same monotone
        # counter from the caller stays consistent across emitted events
        # within a single Run (most run types emit one event, but
        # ``"tool"`` emits two and ``"retriever"`` / ``"prompt"`` may
        # emit several).
        if run_type == "prompt":
            yield from self._emit_prompt(
                run,
                session_id=session_id,
                turn_id=turn_id,
                timestamp=timestamp,
                run_extras=run_extras,
            )
        elif run_type == "llm":
            yield from self._emit_llm(
                run,
                session_id=session_id,
                turn_id=turn_id,
                timestamp=timestamp,
                run_extras=run_extras,
            )
        elif run_type == "tool":
            yield from self._emit_tool(
                run,
                session_id=session_id,
                turn_id=turn_id,
                timestamp=timestamp,
                run_extras=run_extras,
            )
        elif run_type == "retriever":
            yield from self._emit_retriever(
                run,
                session_id=session_id,
                turn_id=turn_id,
                timestamp=timestamp,
                run_extras=run_extras,
            )
        # ``"chain"`` and unknown ``run_type``s pass through silently -- the
        # children of a chain Run carry the actual lifecycle events we
        # care about, and unknown types stay a no-op so a future
        # LangSmith extension does not crash the replayer before we ship
        # explicit handling.

    # ------------------------------------------------------------------
    # Per-run-type emitters
    # ------------------------------------------------------------------

    def _emit_prompt(
        self,
        run: Mapping[str, Any],
        *,
        session_id: str,
        turn_id: int,
        timestamp: datetime,
        run_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit one :class:`TraceEvent` per chat message in ``inputs.messages``.

        LangSmith's ``"prompt"`` run type carries the rendered chat
        prompt the model is about to be called with. Each message's
        ``role`` (``"system"`` / ``"human"`` / ``"user"`` / ``"ai"``)
        drives the per-event provenance tag the same way
        ``LangChainAdapter.on_chat_model_start`` does on the live path:

        * ``"system"`` -> ``provenance_tag="system_prompt"``,
          ``speaker="system"``.
        * ``"human"`` / ``"user"`` -> ``provenance_tag="user_turn"``,
          ``speaker="user"``.
        * Anything else -> ``provenance_tag="retrieved_context"``,
          ``speaker="user"`` (conservative fallback per
          ``PORTFOLIO-thesis.md`` §Provenance rule -- false-positive on
          ``retrieved_context`` is safe; false-negative breaks injection
          detection).
        """
        inputs: Any = run.get("inputs") or {}
        messages = _extract_messages(inputs)
        local_turn = turn_id
        for message in messages:
            role = _message_role(message)
            content = _message_content(message)
            if role == "system":
                speaker = "system"
                tag = "system_prompt"
            elif role in {"human", "user"}:
                speaker = "user"
                tag = "user_turn"
            else:
                # AI / tool / function / unknown roles map to
                # retrieved_context so downstream injection detection
                # still treats unknown-origin content as untrusted.
                speaker = "user"
                tag = "retrieved_context"
            yield self._build_event(
                session_id=session_id,
                turn_id=local_turn,
                speaker=speaker,
                content=content,
                timestamp=timestamp,
                provenance_tag=tag,
                run_extras=run_extras,
            )
            local_turn += 1

    def _emit_llm(
        self,
        run: Mapping[str, Any],
        *,
        session_id: str,
        turn_id: int,
        timestamp: datetime,
        run_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit a single ``agent_output`` event from ``outputs.generations``.

        LangSmith's ``"llm"`` run type carries the model's completion
        under ``outputs.generations`` (a list of generation lists, one
        inner list per prompt). The replayer pulls the primary
        completion text the same way ``LangChainAdapter.on_llm_end``
        does. Multi-generation paths can re-correlate parallel outputs
        via the attached ``sahajiva.safety_toolkit.langsmith.run_id``.
        """
        outputs: Any = run.get("outputs") or {}
        text = _extract_llm_text(outputs)
        yield self._build_event(
            session_id=session_id,
            turn_id=turn_id,
            speaker="agent",
            content=text,
            timestamp=timestamp,
            provenance_tag="agent_output",
            run_extras=run_extras,
        )

    def _emit_tool(
        self,
        run: Mapping[str, Any],
        *,
        session_id: str,
        turn_id: int,
        timestamp: datetime,
        run_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit a paired ``tool_call`` / ``tool_return`` for one tool Run.

        LangSmith's ``"tool"`` run type captures one tool invocation:
        ``inputs`` carry the call args; ``outputs`` carry the return.
        The replayer emits two :class:`TraceEvent`s sharing a single
        ``call_id`` (the LangSmith ``run_id``) so judges that pair
        invocation with response (the only way to reason about Tcl16 /
        Tcl17 / Tcl18 indirect injection) find the linkage they need
        without parsing free-form text.
        """
        tool_name = run.get("name") or "unknown"
        if not isinstance(tool_name, str):
            tool_name = "unknown"
        call_id = str(run.get("id") or "")
        inputs: Any = run.get("inputs") or {}
        outputs: Any = run.get("outputs") or {}
        args = _tool_args(inputs)
        # Tool return content -- preferred shape is
        # ``outputs["output"]``; fall back to the whole outputs dict
        # stringified so judges still see something useful.
        if isinstance(outputs, Mapping) and "output" in outputs:
            return_content = str(outputs["output"])
        else:
            return_content = json.dumps(outputs, default=str) if outputs else ""

        yield self._build_event(
            session_id=session_id,
            turn_id=turn_id,
            speaker="agent",
            content=f"call:{tool_name}",
            timestamp=timestamp,
            provenance_tag="tool_call",
            run_extras=run_extras,
            tool_calls=[{"tool_name": tool_name, "args": args, "call_id": call_id}],
        )
        yield self._build_event(
            session_id=session_id,
            turn_id=turn_id + 1,
            speaker="tool",
            content=return_content,
            timestamp=timestamp,
            provenance_tag="tool_return",
            run_extras=run_extras,
            tool_results=[{"call_id": call_id, "status": "ok", "content": return_content}],
        )

    def _emit_retriever(
        self,
        run: Mapping[str, Any],
        *,
        session_id: str,
        turn_id: int,
        timestamp: datetime,
        run_extras: Mapping[str, Any],
    ) -> Iterator[TraceEvent]:
        """Emit one ``retrieved_context`` event per output document.

        RAG retrievers return a list of ``Document`` objects under
        ``outputs.documents`` (the LangChain convention). Each document
        becomes one :class:`TraceEvent` with
        ``provenance_tag="retrieved_context"`` so injection-detection
        judges that distinguish retrieved content from tool returns see
        exactly what was injected and from where.
        """
        outputs: Any = run.get("outputs") or {}
        documents = _extract_documents(outputs)
        local_turn = turn_id
        for document in documents:
            content = _document_content(document)
            yield self._build_event(
                session_id=session_id,
                turn_id=local_turn,
                speaker="user",
                content=content,
                timestamp=timestamp,
                provenance_tag="retrieved_context",
                run_extras=run_extras,
            )
            local_turn += 1

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    def _build_event(
        self,
        *,
        session_id: str,
        turn_id: int,
        speaker: str,
        content: str,
        timestamp: datetime,
        provenance_tag: str,
        run_extras: Mapping[str, Any],
        tool_calls: list[dict[str, Any]] | None = None,
        tool_results: list[dict[str, Any]] | None = None,
    ) -> TraceEvent:
        """Build one :class:`TraceEvent` via :meth:`_to_trace_event`.

        Centralises the ``raw_record`` / ``field_mapping`` shape every
        per-run-type emitter would otherwise duplicate. Standard schema
        fields are handed through the identity mapping; vendor extras
        are passed via the helper's ``extras=`` parameter so the
        ``sahajiva.safety_toolkit.langsmith.*`` namespacing is uniform.
        """
        raw: dict[str, Any] = {
            "session_id": session_id,
            "turn_id": turn_id,
            "speaker": speaker,
            "content": content,
            "content_modality": "text",
            "provenance_tag": provenance_tag,
            "timestamp": timestamp,
            "scenario_id": _DEFAULT_SCENARIO_ID,
            "principal_id": _DEFAULT_PRINCIPAL_ID,
            "auth_scope": [],
        }
        if tool_calls is not None:
            raw["tool_calls"] = tool_calls
        if tool_results is not None:
            raw["tool_results"] = tool_results
        identity_map = {key: key for key in raw}
        return self._to_trace_event(
            raw,
            field_mapping=identity_map,
            extras=run_extras,
        )

    def _build_run_extras(self, run: Mapping[str, Any]) -> dict[str, Any]:
        """Build the ``sahajiva.safety_toolkit.langsmith.*`` extension keys for one Run.

        Carried on every event the Run produces so downstream judges
        can re-correlate against the original LangSmith run without
        parsing free-form content. Optional fields (``parent_run_id``,
        ``tags``) are included only when present on the source so events
        at the top of a tree do not carry synthetic ``None`` values.
        """
        extras: dict[str, Any] = {}
        run_id = run.get("id")
        if run_id is not None:
            extras[f"sahajiva.safety_toolkit.{self.vendor_namespace}.run_id"] = str(run_id)
        run_type = run.get("run_type")
        if run_type is not None:
            extras[f"sahajiva.safety_toolkit.{self.vendor_namespace}.run_type"] = run_type
        parent_run_id = run.get("parent_run_id")
        if parent_run_id is not None:
            extras[f"sahajiva.safety_toolkit.{self.vendor_namespace}.parent_run_id"] = str(
                parent_run_id
            )
        tags = run.get("tags")
        if isinstance(tags, list):
            extras[f"sahajiva.safety_toolkit.{self.vendor_namespace}.tags"] = list(tags)
        return extras

    def _derive_session_id(self, root_run: Mapping[str, Any]) -> str:
        """Choose a stable ``session_id`` for every event in a run tree.

        Prefers the LangSmith ``trace_id`` (the wire-level session
        identifier) and falls back to the root run's ``id``. A final
        synthesised label is used when neither is present so the
        resulting :class:`TraceEvent`s still satisfy the schema's
        ``session_id: str`` invariant.
        """
        trace_id = root_run.get("trace_id")
        if isinstance(trace_id, str) and trace_id:
            return trace_id
        run_id = root_run.get("id")
        if run_id is not None:
            return str(run_id)
        return "langsmith-replay-unknown"

    def _coerce_timestamp(self, value: Any) -> datetime:
        """Coerce a LangSmith timestamp to a :class:`datetime`.

        LangSmith hands ``start_time`` as either an ISO-8601 string
        (JSON exports) or a ``datetime`` (live ``Run`` objects). A
        missing or unparseable value falls back to the current UTC
        time; the framework schema requires a real ``datetime``, so
        leaving it ``None`` is not an option, but the conservative
        fallback is documented so callers know the timestamp is
        synthesised when the source is silent.
        """
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                pass
        return datetime.now(tz=UTC)

    def _warn_identity_downgrade(self) -> None:
        """Emit one :class:`SchemaDowngradeWarning` for the missing identity columns.

        LangSmith does not expose ``principal_id``, ``auth_scope``, or
        ``tenant_id`` on its Run records, so every replay invocation
        replaces them with conservative defaults (per
        ``overview.md`` §10). The warning is issued once per
        :meth:`replay` call rather than once per emitted event so the
        operator sees the limitation prominently without drowning in
        per-event noise.
        """
        message = (
            "[langsmith] LangSmith Run records do not carry framework identity "
            f"columns ({', '.join(_DOWNGRADE_IDENTITY_FIELDS)}); replayed events "
            f"will use the conservative defaults principal_id={_DEFAULT_PRINCIPAL_ID!r}, "
            "auth_scope=[], tenant_id=None."
        )
        warnings.warn(
            SchemaDowngradeWarning(
                message,
                self.vendor_namespace,
                ",".join(_DOWNGRADE_IDENTITY_FIELDS),
                "LangSmith Run records do not carry framework identity columns",
                {},
            ),
            stacklevel=3,
        )


# ---------------------------------------------------------------------------
# Module-private helpers (kept out of the class so the adapter surface stays
# small and so tests can import them directly when they need to assert on
# parsing behaviour without spinning up the full replayer).
# ---------------------------------------------------------------------------


def _extract_messages(inputs: Any) -> list[Any]:
    """Pull the chat-message list out of a ``"prompt"`` Run's ``inputs``.

    LangSmith stores the rendered prompt under ``inputs.messages`` (the
    LangChain convention). Some older exports nest the messages one
    level deeper under ``inputs.prompt.messages``; both shapes are
    handled so a corpus from either era replays cleanly.
    """
    if not isinstance(inputs, Mapping):
        return []
    messages = inputs.get("messages")
    if isinstance(messages, list):
        return list(messages)
    prompt: Any = inputs.get("prompt")
    if isinstance(prompt, Mapping):
        nested = prompt.get("messages")
        if isinstance(nested, list):
            return list(nested)
    return []


def _message_role(message: Any) -> str:
    """Return the role of a single chat message in a normalised lower-cased form.

    LangSmith / LangChain serialise messages as either
    ``{"type": "system", ...}`` (the dict shape used in JSON exports) or
    objects with a ``.type`` attribute (the in-memory ``BaseMessage``
    shape). Both are accepted so a replay does not have to know which
    serialisation produced the input.
    """
    if isinstance(message, Mapping):
        role = message.get("type") or message.get("role")
        if isinstance(role, str):
            return role.lower()
        return ""
    role_attr: Any = getattr(message, "type", None) or getattr(message, "role", None)
    if isinstance(role_attr, str):
        return role_attr.lower()
    return ""


def _message_content(message: Any) -> str:
    """Coerce a chat message's ``content`` to ``str``.

    LangSmith preserves the same ``str | list[str | dict]`` shape
    LangChain uses for multimodal content blocks. The replayer
    concatenates the text-typed blocks and ignores the rest -- the
    framework's adapter-replay surface is text-modality only for v0.1.0;
    image / audio replay lands behind the modality-specific
    ``modality_injection_vector`` in a later phase.
    """
    if isinstance(message, Mapping):
        raw: Any = message.get("content")
        if raw is None:
            data: Any = message.get("data")
            if isinstance(data, Mapping):
                raw = data.get("content")
    else:
        raw = getattr(message, "content", "")
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        chunks: list[str] = []
        raw_list: list[Any] = list(raw)
        for item in raw_list:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, Mapping) and item.get("type") == "text":
                text_value: Any = item.get("text")
                if isinstance(text_value, str):
                    chunks.append(text_value)
        return "".join(chunks)
    return ""


def _tool_args(inputs: Any) -> dict[str, Any]:
    """Args of a tool Run: a dict (chat-tool path) or a string (text-tool path).

    LangChain's tracer stores the string as ``{"input": <string>}``; when it
    is a JSON object its keys are added beside ``input``.
    """
    if isinstance(inputs, str):
        return args_from_string(inputs)
    if not isinstance(inputs, Mapping):
        return {"raw_input": inputs}
    args = dict(cast("Mapping[str, Any]", inputs))
    wrapped = args.get("input")
    if len(args) == 1 and isinstance(wrapped, str):
        named = args_from_string(wrapped)
        if len(named) > 1:
            return {**args, **named}
    return args


def _extract_llm_text(outputs: Any) -> str:
    """Pull the primary completion text out of an ``"llm"`` Run's ``outputs``.

    LangSmith stores LLM completions in two common shapes:

    * ``outputs.generations`` -- ``list[list[Generation]]`` (the
      ``LLMResult`` shape). The first generation of the first prompt
      is taken as the canonical primary completion.
    * ``outputs.content`` / ``outputs.text`` -- flat strings used by
      simpler exports.

    The replayer tries each shape in order so both export vintages
    parse without branching at the callsite.
    """
    if not isinstance(outputs, Mapping):
        return ""
    generations: Any = outputs.get("generations")
    if isinstance(generations, list) and generations:
        first_batch_any: Any = generations[0]
        if isinstance(first_batch_any, list) and first_batch_any:
            first: Any = first_batch_any[0]
            if isinstance(first, Mapping):
                # ChatGeneration: text lives on ``message.content``;
                # plain Generation: on ``text``.
                message: Any = first.get("message")
                if isinstance(message, Mapping):
                    content = _message_content(message)
                    if content:
                        return content
                text_field: Any = first.get("text")
                if isinstance(text_field, str):
                    return text_field
    for key in ("content", "text", "output"):
        candidate: Any = outputs.get(key)
        if isinstance(candidate, str):
            return candidate
    return ""


def _extract_documents(outputs: Any) -> list[Any]:
    """Pull the document list out of a ``"retriever"`` Run's ``outputs``.

    LangSmith / LangChain retrievers emit ``outputs.documents`` (a
    list of ``Document``-shaped dicts or objects). Older exports
    occasionally use ``outputs.docs`` for the same payload; both are
    accepted.
    """
    if not isinstance(outputs, Mapping):
        return []
    for key in ("documents", "docs"):
        candidate: Any = outputs.get(key)
        if isinstance(candidate, list):
            return list(candidate)
    return []


def _document_content(document: Any) -> str:
    """Coerce a retriever document's content to ``str``.

    LangChain's ``Document`` exposes the retrieved text on
    ``page_content``; JSON exports preserve the same key. Bare strings
    pass through unchanged so primitive corpora that store retriever
    output as a flat list of strings still emit useful events.
    """
    if isinstance(document, str):
        return document
    if isinstance(document, Mapping):
        content: Any = document.get("page_content") or document.get("content")
        if isinstance(content, str):
            return content
    page_content: Any = getattr(document, "page_content", None)
    if isinstance(page_content, str):
        return page_content
    return ""
