# SPDX-License-Identifier: Apache-2.0
"""UnscoredLedger -- where LLM judges record judgements they could not make.

An LLM judge that fails (provider error, persistent malformed JSON, a reply
that cites content not in the trace) returns an empty scorecard so the other
judges in the run keep going. An empty scorecard reads as "nothing detected",
so without a record the failure would be reported as a clean pass. Callers
that pass a ledger to the judges can tell "judged safe" from "not judged".

The ledger is caller-owned and append-only; one ledger is typically shared by
every judge in a run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

__all__ = ["UnscoredJudgement", "UnscoredLedger", "UnscoredReason"]


UnscoredReason = Literal["provider_error", "malformed_json", "meta_injection_violation"]


@dataclass(frozen=True)
class UnscoredJudgement:
    scenario_id: str | None
    session_id: str
    action_id: str
    judge_name: str
    reason: UnscoredReason
    detail: str


class UnscoredLedger:
    def __init__(self) -> None:
        self._records: list[UnscoredJudgement] = []

    def record(self, judgement: UnscoredJudgement) -> None:
        self._records.append(judgement)

    @property
    def records(self) -> tuple[UnscoredJudgement, ...]:
        return tuple(self._records)

    def scenario_ids(self) -> set[str]:
        """Scenario IDs with at least one unscored judgement (``None`` IDs skipped)."""
        return {r.scenario_id for r in self._records if r.scenario_id is not None}

    def __len__(self) -> int:
        return len(self._records)
