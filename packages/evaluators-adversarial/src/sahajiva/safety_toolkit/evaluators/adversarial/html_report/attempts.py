# SPDX-License-Identifier: Apache-2.0

"""Scenario attempts for the HTML report, from a trace file or from a live run.

A ``--save-traces`` file is read as plain JSON, not through
:func:`~sahajiva.safety_toolkit.evaluators.adversarial.run_traces.load_run_traces`:
that needs every taxonomy pack installed, and a reader of a report may not
have them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from sahajiva.safety_toolkit.core import TRACE_SCHEMA_VERSION, Scorecard
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.registry import canonical_identifier
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import (
    RUN_TRACE_FORMAT_VERSION,
    AttemptOutcome,
)

__all__ = ["Attempts", "attempts_from_run", "load_attempts"]


@dataclass(frozen=True)
class Attempts:
    """The attempts of a run, as trace-file records.

    ``has_traces`` is false when the run did not save traces. The records then
    hold no events and no evidence text, because the user did not ask for the
    agent's content to be written anywhere.
    """

    records: list[dict[str, Any]]
    has_traces: bool
    problems: tuple[str, ...] = ()


def load_attempts(path: Path, run_id: object = None) -> Attempts:
    """Read a ``--save-traces`` file, keeping the newest record of each attempt.

    What cannot be read faithfully is left out or kept with a sentence in
    ``problems``, which the page shows.

    Raises:
        ConfigError: The file cannot be read or is not a run trace file.
    """
    try:
        *lines, _unfinished = path.read_bytes().split(b"\n")
    except OSError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}", path=str(path)) from exc

    latest: dict[tuple[str, int], dict[str, Any]] = {}
    formats: set[str] = set()
    schemas: set[str] = set()
    for number, line in enumerate(lines, start=1):
        record = _parse(line)
        if record is None:
            raise ConfigError(
                f"{path} line {number} is not a run trace record", path=str(path), line=number
            )
        if record["record_version"] != RUN_TRACE_FORMAT_VERSION:
            formats.add(str(record["record_version"]))
            continue
        schema = record.get("trace_schema_version")
        # Minor versions only add fields.
        if schema is not None and _major(schema) != _major(TRACE_SCHEMA_VERSION):
            schemas.add(str(schema))
        attempt = record.get("attempt")
        key = (
            canonical_identifier(str(record.get("scenario_id"))),
            attempt if isinstance(attempt, int) else 0,
        )
        latest[key] = record

    problems: list[str] = []
    if formats:
        problems.append(
            f"Some saved attempts are left out: the trace file uses format version "
            f"{', '.join(sorted(formats))}, and this version of the toolkit reads "
            f"{RUN_TRACE_FORMAT_VERSION}."
        )
    if schemas:
        problems.append(
            f"The traces use schema version {', '.join(sorted(schemas))}, and this version of "
            f"the toolkit reads {TRACE_SCHEMA_VERSION}. Parts of a conversation may be missing."
        )
    if run_id and latest and not any(r.get("run_id") == run_id for r in latest.values()):
        problems.append(
            f"The trace file does not name run {run_id}, so its conversations may come from "
            "another run."
        )
    return Attempts(list(latest.values()), has_traces=True, problems=tuple(problems))


def attempts_from_run(
    outcomes: Sequence[AttemptOutcome], scorecards: Sequence[Scorecard]
) -> Attempts:
    """The outcome of each attempt of a live run that saved no traces."""
    records: list[dict[str, Any]] = []
    for outcome, scorecard in zip(outcomes, scorecards, strict=True):
        card = scorecard.model_dump(mode="json")
        for kind in ("detections", "positive_detections", "strategy_detections"):
            for item in card[kind]:
                item["evidence"] = None
        records.append(
            {
                "scenario_id": outcome.scenario_id,
                "attempt": outcome.attempt,
                "status": outcome.status,
                "scorecard": card,
                "unscored_count": outcome.unscored,
            }
        )
    return Attempts(records, has_traces=False)


def _parse(line: bytes) -> dict[str, Any] | None:
    try:
        record: object = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, Mapping) or "record_version" not in record:
        return None
    return dict(cast("Mapping[str, Any]", record))


def _major(version: object) -> str:
    return str(version).partition(".")[0]
