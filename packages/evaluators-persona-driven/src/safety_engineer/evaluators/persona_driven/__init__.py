# SPDX-License-Identifier: Apache-2.0
"""Public API for ``safety_engineer.evaluators.persona_driven``.

RecoSafe persona-driven evaluator. Drives a :class:`PersonaSimulator`
against a target agent across many sessions, runs a per-session
:class:`Judge`, and aggregates results into an
:class:`AggregatedScorecard` via a :class:`BehavioralAggregator`.
"""

from safety_engineer.evaluators.persona_driven.runner import PersonaDrivenRunner

__all__ = ["PersonaDrivenRunner"]
