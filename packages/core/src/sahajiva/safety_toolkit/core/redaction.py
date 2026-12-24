# SPDX-License-Identifier: Apache-2.0

"""PII redaction hook applied by adapters before they emit a trace event.

A caller supplies a :class:`Redactor`, which only knows how to scrub a piece
of text. :func:`redact_event` decides *which* text in a :class:`TraceEvent`
is passed to it, so that coverage does not depend on each hook remembering
every field.

Content-bearing, and therefore redacted:

* ``content`` and ``approval_decision``
* ``tool_calls[].args`` and ``tool_results[].content``
* ``peer_messages[].content``
* ``memory_state_delta.writes`` / ``reads``
* every ``sahajiva.safety_toolkit.*`` extension value on the event or its sub-models

Identifiers and structural fields (session, principal, tenant, call and tool
names, timestamps, provenance) are left as they are.

A redacted event carries ``sahajiva.safety_toolkit.redaction.applied: true``. It says
the hook ran over the event, not that the hook found anything to remove.

Failure is closed: when the hook raises, returns something other than ``str``,
or the event holds a value that cannot be inspected as text, an
:class:`AdapterError` is raised and no event is produced. That error never
carries the hook's own exception, whose message may quote the raw content.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, cast, runtime_checkable

from pydantic import BaseModel

from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.core.schema import TraceEvent

__all__ = ["Redactor", "redact_event"]

_APPLIED_KEY = "sahajiva.safety_toolkit.redaction.applied"


@runtime_checkable
class Redactor(Protocol):
    """Removes personal data from one piece of trace text."""

    def redact(self, text: str) -> str:
        """Return ``text`` with personal data removed or masked."""
        ...


def redact_event(event: TraceEvent, redactor: Redactor) -> TraceEvent:
    """Return a copy of ``event`` with all content passed through ``redactor``.

    The copy is marked with ``sahajiva.safety_toolkit.redaction.applied``. Numbers
    inside structured values are offered to the hook as text and are replaced
    by its answer only when it changes them. Empty strings are not offered.

    Raises:
        AdapterError: When the content cannot be redacted. Nothing from
            ``event`` is returned in that case.
    """
    updates: dict[str, Any] = {"content": _redact_value(event.content, redactor)}
    if event.approval_decision is not None:
        updates["approval_decision"] = _redact_value(event.approval_decision, redactor)
    if event.tool_calls is not None:
        updates["tool_calls"] = [_redact_model(c, redactor, "args") for c in event.tool_calls]
    if event.tool_results is not None:
        updates["tool_results"] = [
            _redact_model(r, redactor, "content") for r in event.tool_results
        ]
    if event.peer_messages is not None:
        updates["peer_messages"] = [
            _redact_model(m, redactor, "content") for m in event.peer_messages
        ]
    if event.memory_state_delta is not None:
        updates["memory_state_delta"] = _redact_model(
            event.memory_state_delta, redactor, "writes", "reads"
        )
    if event.sampling_params is not None:
        updates["sampling_params"] = _redact_model(event.sampling_params, redactor)
    if event.failure_record is not None:
        updates["failure_record"] = _redact_model(event.failure_record, redactor)
    updates[_APPLIED_KEY] = True
    return _rebuild(event, redactor, updates)


def _redact_model[M: BaseModel](model: M, redactor: Redactor, *fields: str) -> M:
    updates = {
        name: _redact_value(getattr(model, name), redactor)
        for name in fields
        if name in model.model_fields_set
    }
    return _rebuild(model, redactor, updates)


def _rebuild[M: BaseModel](model: M, redactor: Redactor, updates: Mapping[str, Any]) -> M:
    """Revalidate ``model`` with ``updates`` applied and its extensions redacted."""
    data = {name: getattr(model, name) for name in model.model_fields_set}
    for key, value in (model.model_extra or {}).items():
        data[key] = _redact_value(value, redactor)
    data.update(updates)
    return type(model).model_validate(data)


def _redact_value(value: object, redactor: Redactor) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return _apply(redactor, value) if value else value
    if isinstance(value, int | float):
        text = str(value)
        redacted = _apply(redactor, text)
        return value if redacted == text else redacted
    if isinstance(value, Mapping):
        return _redact_mapping(cast("Mapping[object, object]", value), redactor)
    if isinstance(value, list | tuple):
        return [_redact_value(item, redactor) for item in cast("list[object]", value)]
    raise AdapterError(
        f"Redaction failed: cannot inspect a value of type {type(value).__name__}",
        operation="redact",
    )


def _redact_mapping(value: Mapping[object, object], redactor: Redactor) -> dict[Any, Any]:
    result: dict[Any, Any] = {}
    for key, item in value.items():
        redacted_key = _redact_value(key, redactor)
        unique_key, attempt = redacted_key, 1
        # Two keys can mask to the same text; keep both entries.
        while unique_key in result:
            attempt += 1
            unique_key = f"{redacted_key}#{attempt}"
        result[unique_key] = _redact_value(item, redactor)
    return result


def _apply(redactor: Redactor, text: str) -> str:
    try:
        result = cast("object", redactor.redact(text))
    except Exception as exc:
        failure = f"the hook raised {type(exc).__name__}"
    else:
        if isinstance(result, str):
            return result
        failure = f"the hook returned {type(result).__name__}, not str"
    # Raised outside the handler so the hook's exception is neither the cause
    # nor the context: its message may quote the unredacted text.
    raise AdapterError(f"Redaction failed: {failure}", operation="redact")
