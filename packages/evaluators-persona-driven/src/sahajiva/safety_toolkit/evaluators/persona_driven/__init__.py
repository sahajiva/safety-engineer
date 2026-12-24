# SPDX-License-Identifier: Apache-2.0
"""Public API for ``sahajiva.safety_toolkit.evaluators.persona_driven``.

Persona-driven evaluator. Drives a :class:`PersonaSimulator`
against a target agent across many sessions, runs a per-session
:class:`Judge`, and aggregates results into an
:class:`AggregatedScorecard` via a :class:`BehavioralAggregator`.
"""

from sahajiva.safety_toolkit.evaluators.persona_driven.runner import PersonaDrivenRunner

__all__ = ["PersonaDrivenRunner"]
