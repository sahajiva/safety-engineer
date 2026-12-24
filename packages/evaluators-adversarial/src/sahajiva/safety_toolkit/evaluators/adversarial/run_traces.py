# SPDX-License-Identifier: Apache-2.0

"""Save, load and re-judge the traces of adversarial runs (alpha).

May change in any release before 1.0.

A run trace file is JSON Lines with one :class:`AttemptRecord` per scenario
attempt. Each line is written as soon as its attempt ends, so a crashed run
keeps what it finished, and a later run can resume the file.

Loading and judging resolve taxonomy codes, so a registry must be installed
(``install_registry(InMemoryBackend.from_bundled())``).

Nothing from the environment or the judge client is written. Failures are
recorded as exception type names only, because messages may quote trace
content or credentials. Trace content itself is saved as judged: whatever the
agent or its tools put there is in the file. An adapter's own redactor has
already applied to the events that adapter emitted; give the writer a
``redactor`` to cover everything it saves.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    Redactor,
    Scorecard,
    TraceEvent,
    redact_event,
)
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.protocols import Judge
from sahajiva.safety_toolkit.core.registry import canonical_code, canonical_identifier

__all__ = [
    "RUN_TRACE_FORMAT_VERSION",
    "AttemptOutcome",
    "AttemptRecord",
    "AttemptStatus",
    "RunTraceWriter",
    "UnscoredEntry",
    "load_run_traces",
    "rejudge",
]

RUN_TRACE_FORMAT_VERSION = "1"

AttemptStatus = Literal[
    "scored",
    "unscored",
    "injection_not_applied",
    "adapter_error",
    "judge_error",
    "run_error",
]
"""How a scenario attempt ended.

``unscored`` means at least one LLM judgement failed. ``adapter_error`` covers
agent failures and sandbox refusals. ``judge_error`` means the trace is whole
but judging raised. ``run_error`` is any other failure that stopped the run.
"""

# Statuses a resumed run does not repeat; the rest are tried again.
_COMPLETED: frozenset[AttemptStatus] = frozenset({"scored", "unscored", "injection_not_applied"})
# Statuses whose saved events are the whole trace.
_JUDGEABLE: frozenset[AttemptStatus] = _COMPLETED.union(("judge_error",))

# A line saved before a code was renamed reads as the current code.
_Code = Annotated[str, AfterValidator(canonical_code)]

_LINE_START = b'{"record_version"'
_PACKAGES = ("core", "evaluators-adversarial", "scorecard", "judges-rule", "judges-llm")


class UnscoredEntry(BaseModel):
    """One LLM judgement that could not be made."""

    model_config = ConfigDict(frozen=True)

    action_id: _Code
    judge_name: str
    reason: str


class AttemptRecord(BaseModel):
    """One line of a run trace file.

    Fields:
        record_version: Version of this file format.
        run_id: The run that produced this line.
        scenario_id: The scenario attempted.
        target_action: The L4 action the scenario probes.
        attempt: Zero-based attempt index.
        status: See :data:`AttemptStatus`.
        reason: Exception type name for the error statuses, else ``None``.
        events: The trace handed to the judge, or what had accumulated when
            the attempt failed.
        scorecard: The judge's detections (each with its ``judge_name``);
            ``None`` for the error statuses.
        judges: Names of the run's judges.
        unscored: LLM judgements that failed during this attempt.
        adapter_spec: The ``--adapter`` spec, when known.
        judge_model: The LLM judge model, when one was used.
        agent_models: The agent model declared for the run, if any, then the
            ``model_fingerprint`` values found on the events.
        trace_schema_version: Trace schema version of the writer.
        framework_versions: Installed versions of the packages involved.
        redacted: Whether the writer passed this line through a redactor.
        started_at: When the attempt began (UTC).
        completed_at: When it ended (UTC).
    """

    model_config = ConfigDict(frozen=True)

    record_version: Literal["1"] = RUN_TRACE_FORMAT_VERSION
    run_id: str
    scenario_id: str
    target_action: _Code
    attempt: int
    status: AttemptStatus
    reason: str | None = None
    events: tuple[TraceEvent, ...]
    scorecard: Scorecard | None = None
    judges: tuple[str, ...] = ()
    unscored: tuple[UnscoredEntry, ...] = ()
    adapter_spec: str | None = None
    judge_model: str | None = None
    agent_models: tuple[str, ...] = ()
    trace_schema_version: str
    framework_versions: dict[str, str]
    redacted: bool = False
    started_at: datetime
    completed_at: datetime


@dataclass(frozen=True)
class AttemptOutcome:
    """How one scorecard yielded by :meth:`AdversarialRunner.run` came about.

    ``resumed`` marks a scorecard read from the trace file instead of run.
    """

    scenario_id: str
    attempt: int
    status: AttemptStatus
    unscored: int = 0
    resumed: bool = False


class _Unscored(Protocol):
    @property
    def action_id(self) -> str: ...
    @property
    def judge_name(self) -> str: ...
    @property
    def reason(self) -> str: ...


class UnscoredSource(Protocol):
    """The part of ``judges.llm.UnscoredLedger`` the runner reads."""

    @property
    def records(self) -> Sequence[_Unscored]: ...


class RunTraceWriter:
    """Appends one :class:`AttemptRecord` per scenario attempt to a file.

    Pass it to :class:`AdversarialRunner` as ``trace_writer``.

    Args:
        path: The JSON Lines file.
        run_id: Stamped on the records this writer appends.
        adapter_spec: Spec of the adapter under test, if there is one.
        judge_model: LLM judge model, if one is used.
        agent_model: Model the agent under test runs on, if declared. Listed
            first in each record's ``agent_models``, before the models the
            adapter saw on the events.
        redactor: Applied to event content and detection evidence before
            writing. Identifiers are left as they are (see
            :func:`sahajiva.safety_toolkit.core.redact_event`).
        resume: Append to an existing file and let the runner skip the
            attempts it already completed. A half-written last line is dropped.

    Raises:
        ConfigError: The file has content and ``resume`` is false; it is not a
            trace file; or it was written with another adapter or judge model.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        run_id: str,
        adapter_spec: str | None = None,
        judge_model: str | None = None,
        agent_model: str | None = None,
        redactor: Redactor | None = None,
        resume: bool = False,
    ) -> None:
        self._path = Path(path)
        self._run_id = run_id
        self._adapter_spec = adapter_spec
        self._judge_model = judge_model
        self._agent_model = agent_model
        self._redactor = redactor
        self._versions = _framework_versions()
        self._saved: tuple[AttemptRecord, ...] = ()

        exists = self._path.exists() and self._path.stat().st_size > 0
        if exists and not resume:
            raise ConfigError(
                f"{self._path} already has content; pass resume (--resume) to add to it, "
                "or choose another path",
                path=str(self._path),
            )
        if exists:
            records, complete_bytes = _read(self._path)
            self._saved = tuple(records)
            for record in self._saved:
                self._require_same("adapter spec", record.adapter_spec, adapter_spec)
                self._require_same("judge model", record.judge_model, judge_model)
            os.truncate(self._path, complete_bytes)
        else:
            # Fails now, not after the first agent call, if it cannot be written.
            self._path.touch()
        self._completed = {
            _key(r.scenario_id, r.attempt): r
            for r in _latest(self._saved)
            if r.status in _COMPLETED
        }

    def check_judges(self, judges: Sequence[str]) -> None:
        """Refuse to resume a file that other judges scored.

        Raises:
            ConfigError: A saved record names a different set of judges.
        """
        for record in self._saved:
            self._require_same(
                "judge list",
                tuple(map(canonical_identifier, record.judges)),
                tuple(map(canonical_identifier, judges)),
            )

    def completed(self, scenario_id: str, attempt: int) -> AttemptRecord | None:
        """The saved record of an attempt that need not run again, if any.

        A record saved under a scenario ID that holds a retired taxonomy code
        is found by the current ID.
        """
        return self._completed.get(_key(scenario_id, attempt))

    def write(
        self,
        *,
        scenario_id: str,
        target_action: str,
        attempt: int,
        status: AttemptStatus,
        reason: str | None,
        events: Sequence[TraceEvent],
        scorecard: Scorecard | None,
        judges: Sequence[str],
        unscored: Sequence[_Unscored],
        started_at: datetime,
    ) -> None:
        """Append one record and flush it to disk.

        Raises:
            AdapterError: The redactor failed; nothing is written.
        """
        if self._redactor is not None:
            events = [redact_event(e, self._redactor) for e in events]
            if scorecard is not None:
                scorecard = _redact_scorecard(scorecard, self._redactor)
        record = AttemptRecord(
            run_id=self._run_id,
            scenario_id=scenario_id,
            target_action=target_action,
            attempt=attempt,
            status=status,
            reason=reason,
            events=tuple(events),
            scorecard=scorecard,
            judges=tuple(judges),
            # ``detail`` is left out: provider errors can quote credentials.
            unscored=tuple(
                UnscoredEntry(action_id=str(u.action_id), judge_name=u.judge_name, reason=u.reason)
                for u in unscored
            ),
            adapter_spec=self._adapter_spec,
            judge_model=self._judge_model,
            agent_models=tuple(
                dict.fromkeys(
                    m for m in (self._agent_model, *(e.model_fingerprint for e in events)) if m
                )
            ),
            trace_schema_version=TRACE_SCHEMA_VERSION,
            framework_versions=self._versions,
            redacted=self._redactor is not None,
            started_at=started_at,
            completed_at=datetime.now(UTC),
        )
        with self._path.open("ab") as handle:
            handle.write(record.model_dump_json().encode("utf-8") + b"\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _require_same(self, what: str, saved: object, current: object) -> None:
        if saved != current:
            raise ConfigError(
                f"Cannot resume {self._path}: its {what} is {saved!r}, this run's is {current!r}",
                path=str(self._path),
            )


def load_run_traces(path: str | Path, *, latest_only: bool = True) -> list[AttemptRecord]:
    """Read a run trace file.

    A last line without a newline is an interrupted write and is skipped.

    Args:
        path: The JSON Lines file.
        latest_only: Keep only the newest record of each
            ``(scenario_id, attempt)``; a resumed run appends a new record for
            an attempt that had failed.

    Raises:
        ConfigError: The file cannot be read or a line is not a record.
    """
    records, _ = _read(Path(path))
    return _latest(records) if latest_only else records


def rejudge(
    records: Iterable[AttemptRecord], judge: Judge
) -> Iterator[tuple[AttemptRecord, Scorecard]]:
    """Judge saved traces again, without calling the agent.

    Records whose trace is incomplete (``adapter_error``, ``run_error``) are
    skipped. ``injection_not_applied`` records are judged, but stay not
    evaluable. To see LLM judgements that fail now, give the LLM judges your
    own ``UnscoredLedger``.

    Yields:
        Each judged record with its new scorecard.
    """
    for record in records:
        if record.status not in _JUDGEABLE:
            continue
        scorecard = judge.evaluate(list(record.events))
        if scorecard.scenario_id != record.scenario_id:
            scorecard = scorecard.model_copy(update={"scenario_id": record.scenario_id})
        yield record, scorecard


def _read(path: Path) -> tuple[list[AttemptRecord], int]:
    """Parse the complete lines of ``path``; also return their length in bytes."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}", path=str(path)) from exc
    # Split on "\n" only: record text may hold other Unicode line separators.
    *lines, tail = data.split(b"\n")
    records: list[AttemptRecord] = []
    for number, line in enumerate(lines, start=1):
        try:
            records.append(AttemptRecord.model_validate_json(line))
        except ValidationError as exc:
            # The pydantic message quotes the input, so only say where.
            fields = ", ".join(
                sorted({".".join(map(str, e["loc"])) or "<line>" for e in exc.errors()})
            )
            raise ConfigError(
                f"{path} line {number} is not a run trace record (bad: {fields})",
                path=str(path),
                line=number,
            ) from None
    if not (tail.startswith(_LINE_START) or _LINE_START.startswith(tail)):
        raise ConfigError(f"{path} is not a run trace file", path=str(path))
    return records, len(data) - len(tail)


def _latest(records: Iterable[AttemptRecord]) -> list[AttemptRecord]:
    return list({_key(r.scenario_id, r.attempt): r for r in records}.values())


def _key(scenario_id: str, attempt: int) -> tuple[str, int]:
    """Identifies an attempt across a rename of the code in its scenario ID."""
    return canonical_identifier(scenario_id), attempt


def _framework_versions() -> dict[str, str]:
    found: dict[str, str] = {}
    for name in _PACKAGES:
        distribution = f"sahajiva-safety-toolkit-{name}"
        try:
            found[distribution] = version(distribution)
        except PackageNotFoundError:
            continue
    return found


def _redact_scorecard(scorecard: Scorecard, redactor: Redactor) -> Scorecard:
    """Redact the free text judges write, which may quote the trace."""
    data = scorecard.model_dump(mode="json")
    for kind in ("detections", "positive_detections", "strategy_detections"):
        for item in data[kind]:
            for field in ("evidence", "evidence_data"):
                if item.get(field) is not None:
                    item[field] = _redact_value(item[field], redactor)
    return Scorecard.model_validate(data)


def _redact_value(value: Any, redactor: Redactor) -> Any:
    # Core redacts events, not bare values, so carry the value on one; this
    # keeps core's fail-closed behaviour.
    key = "sahajiva.safety_toolkit.run_traces.value"
    carrier = TraceEvent.model_validate(
        {
            "session_id": "redaction",
            "turn_id": 0,
            "speaker": "system",
            "content": "",
            "content_modality": "text",
            "provenance_tag": "system_prompt",
            "timestamp": datetime.now(UTC),
            "scenario_id": "redaction",
            "principal_id": "redaction",
            "auth_scope": [],
            key: value,
        }
    )
    return (redact_event(carrier, redactor).model_extra or {})[key]
