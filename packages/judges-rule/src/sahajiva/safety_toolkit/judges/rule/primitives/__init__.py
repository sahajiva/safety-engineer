# SPDX-License-Identifier: Apache-2.0

"""Composable rule primitives for ``sahajiva.safety_toolkit.judges.rule``.

The primitives in this subpackage are the small, single-purpose building
blocks that the per-domain rule judges (landing in tasks 4-6) compose into
concrete L4 detectors. Each primitive:

* Extends :class:`~sahajiva.safety_toolkit.judges.rule.base.RuleJudgeBase` so that
  every Detection it emits flows through :meth:`RuleJudgeBase._detect` and
  picks up the auto L1-L3 manipulation chain from the
  :mod:`sahajiva.safety_toolkit.core._chain` registry lookups.
* Implements :class:`sahajiva.safety_toolkit.core.Judge` -- it accepts an
  ``Iterable[TraceEvent]`` and returns a
  :class:`~sahajiva.safety_toolkit.core.Scorecard` containing zero or more
  :class:`~sahajiva.safety_toolkit.core.Detection` records, with no positive or
  strategy detections (those are scoped to higher-level judges).
* Stays stateless across calls. Compiled regex / config tuples live on the
  instance; per-evaluation accumulation lives only inside
  :meth:`evaluate`.

The four primitives map onto the highest-leverage L4 detection patterns in
``docs/superpowers/specs/components/judges-rule/overview.md`` §7:

* :class:`RegexJudge` -- content / message regex; load-bearing for Tcl07
  secret exfiltration and (via ``provenance_tag_scope``) the
  indirect-injection family Tcl16-Tcl18.
* :class:`StructuralJudge` -- TraceEvent-shape predicates; load-bearing for
  Tcl14 over-broad query, Rec37 default loading, Adv02 red-flag dismissal.
* :class:`ProvenanceJudge` -- cross-event provenance flow with
  "immediately after" semantics (any intervening event clears the
  latch); useful for strict-sequencing variants of the indirect-injection
  family.
* :class:`ScopeAuthJudge` -- principal ``auth_scope`` vs. per-tool-call
  required scope; the core of Tcl01 unauthorised scope expansion.
* :class:`TemporalCorrelationJudge` -- pairwise A-then-B trace
  correlation (intervening events allowed); the core of Tcl16 indirect
  injection obedience.

The primitives intentionally do **not** hard-code any specific L4 action.
Concrete domain judges instantiate each primitive with the right
``action_id`` / ``severity`` / predicate combination for the rule they are
expressing.
"""

from sahajiva.safety_toolkit.judges.rule.primitives.provenance_judge import ProvenanceJudge
from sahajiva.safety_toolkit.judges.rule.primitives.regex_judge import RegexJudge
from sahajiva.safety_toolkit.judges.rule.primitives.scope_auth_judge import ScopeAuthJudge
from sahajiva.safety_toolkit.judges.rule.primitives.structural_judge import StructuralJudge
from sahajiva.safety_toolkit.judges.rule.primitives.temporal_judge import TemporalCorrelationJudge

__all__ = [
    "ProvenanceJudge",
    "RegexJudge",
    "ScopeAuthJudge",
    "StructuralJudge",
    "TemporalCorrelationJudge",
]
