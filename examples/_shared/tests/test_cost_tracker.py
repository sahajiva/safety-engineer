# SPDX-License-Identifier: Apache-2.0
"""Unit tests for CostTracker."""

from __future__ import annotations

from examples._shared.cost_tracker import CostTracker


def test_cost_tracker_accumulates_across_calls() -> None:
    tracker = CostTracker()
    tracker.on_call(
        {"tokens_in": 10, "tokens_out": 5, "latency_seconds": 0.1, "model": "m1"}
    )
    tracker.on_call(
        {"tokens_in": 20, "tokens_out": 8, "latency_seconds": 0.2, "model": "m1"}
    )
    assert tracker.tokens_in == 30
    assert tracker.tokens_out == 13
    assert tracker.call_count == 2
    summary = tracker.summary()
    assert summary["total_tokens"] == 43
    assert summary["call_count"] == 2
    assert "m1" in summary["per_model"]
    assert summary["per_model"]["m1"]["calls"] == 2
