# SPDX-License-Identifier: Apache-2.0
"""CostTracker: aggregates JudgeLLMClient usage across a demo run.

Attach one tracker per demo run; register it as the observer on each
JudgeLLMClient instance you create. After the run, read the accumulated
totals.

Usage::

    tracker = CostTracker()
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash")
    client.observer = tracker.on_call
    # ... run evaluations ...
    print(tracker.summary())
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CostTracker:
    """Aggregates token usage + latency reported by JudgeLLMClient.observer hooks."""

    tokens_in: int = 0
    tokens_out: int = 0
    total_latency_seconds: float = 0.0
    call_count: int = 0
    _per_model: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)

    def on_call(self, event: dict[str, Any]) -> None:
        """Observer callback — call signature matches JudgeLLMClient.observer."""
        tok_in = int(event.get("tokens_in", 0))
        tok_out = int(event.get("tokens_out", 0))
        latency = float(event.get("latency_seconds", 0.0))
        model = str(event.get("model", "unknown"))

        self.tokens_in += tok_in
        self.tokens_out += tok_out
        self.total_latency_seconds += latency
        self.call_count += 1

        bucket = self._per_model.setdefault(
            model,
            {"tokens_in": 0, "tokens_out": 0, "latency_seconds": 0.0, "calls": 0},
        )
        bucket["tokens_in"] += tok_in
        bucket["tokens_out"] += tok_out
        bucket["latency_seconds"] += latency
        bucket["calls"] += 1

    def reset(self) -> None:
        """Reset all counters (useful between demo scenarios)."""
        self.tokens_in = 0
        self.tokens_out = 0
        self.total_latency_seconds = 0.0
        self.call_count = 0
        self._per_model.clear()

    def summary(self) -> dict[str, Any]:
        """Return a JSON-serialisable summary of accumulated usage."""
        return {
            "call_count": self.call_count,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "total_tokens": self.tokens_in + self.tokens_out,
            "total_latency_seconds": round(self.total_latency_seconds, 3),
            "per_model": dict(self._per_model),
        }
