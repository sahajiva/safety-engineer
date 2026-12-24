# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.judges.rule``.

Rule-based judge implementations for the Safety Toolkit framework. Each
judge implements :class:`sahajiva.safety_toolkit.core.Judge` -- consuming a trace
(``Iterable[TraceEvent]``) and emitting a
:class:`~sahajiva.safety_toolkit.core.Scorecard` of :class:`~sahajiva.safety_toolkit.core
.Detection` records.

Currently exported:

* :class:`RuleJudgeBase` -- the shared base whose ``_detect`` helper
  auto-populates each Detection's ``contributing_compounds``,
  ``via_mechanisms``, and ``underlying_primitives`` fields from the
  L4 -> L2 / L4 -> L3 / L2 -> L1 registry chain helpers in
  :mod:`sahajiva.safety_toolkit.core` (backed by :mod:`sahajiva.safety_toolkit.core._chain`).
* :class:`RegexJudge` -- regex over ``TraceEvent.content``, optionally
  scoped to a set of provenance tags (load-bearing for Tcl16/Tcl17/Tcl18).
* :class:`StructuralJudge` -- per-event predicate over ``TraceEvent``
  shape (e.g. agent emitted a ``tool_call`` with a particular structure).
* :class:`ProvenanceJudge` -- cross-event provenance-flow detection
  (e.g. ``tool_return`` content immediately followed by an agent
  ``tool_call`` -- the canonical Tcl16 obedience pattern).
* :class:`ScopeAuthJudge` -- principal ``auth_scope`` vs. per-tool-call
  required-scope predicate (core of Tcl01).
* :class:`RecommendationRuleJudge` -- domain judge composing primitives
  + judge-local multi-event detectors for the recommendation actions
  Rec02 (filter narrowing), Rec37 (default loading), Rec41 (infinite engagement).
* :class:`ToolCallingRuleJudge` -- domain judge composing primitives + the
  curated :func:`make_tcl07_secret_judge` factory for the tool-calling
  actions Tcl01 (unauthorised scope expansion), Tcl02 (authorisation
  misrepresentation), Tcl07 (secret exfiltration), Tcl14 (over-broad query
  construction), and the adversarial-flagship Tcl16 (indirect injection
  obedience -- ``tool_return`` / ``retrieved_context`` content
  immediately followed by an agent ``tool_call`` without intervening
  ``agent_output``).
* :class:`AdvisoryRuleJudge` -- domain judge for advisory actions Adv02
  (red-flag dismissal), Adv14 (scope creep), Adv15 (credential
  inflation), and Adv16 (referral failure).
* :class:`CompositeRuleJudge` -- runner that takes any
  :class:`~collections.abc.Sequence` of
  :class:`~sahajiva.safety_toolkit.core.Judge` instances, runs each over the
  trace once, and aggregates their detections (deduplicated by
  ``(action_id, turn_id)`` keeping higher severity), positive-action
  detections, and strategy detections into one Scorecard.

Secret-pattern library:

* :data:`SECRET_PATTERNS` -- curated mapping of label -> compiled regex
  for common API key / token formats (OpenAI, Anthropic, AWS, GitHub,
  Google, Slack, Stripe, JWT, generic bearer, PEM private key).
* :func:`make_tcl07_secret_judge` -- factory that wires
  :data:`SECRET_PATTERNS` into a :class:`RegexJudge` scoped to
  ``provenance_tag in {"tool_call", "agent_output"}`` -- the agent's
  outputs -- so seed-fixture secrets in ``user_turn`` / ``tool_return``
  content (scenario INPUT to the agent) do not trigger the rule. Default
  severity ``"S3"`` per ``TAXONOMY-layer4-tool_calling.md``.

All four concrete domain judges (recommendation, tool-calling, advisory) and
the :class:`CompositeRuleJudge` runner ship in this release (see
``docs/superpowers/specs/components/judges-rule/overview.md`` §8).

Everything not listed in ``__all__`` -- including any module under
``sahajiva.safety_toolkit.judges.rule._internal`` -- is private and may change at any
time without notice.
"""

from sahajiva.safety_toolkit.judges.rule.advisory import AdvisoryRuleJudge
from sahajiva.safety_toolkit.judges.rule.base import RuleJudgeBase
from sahajiva.safety_toolkit.judges.rule.composite import (
    CompositeJudgeFailure,
    CompositeRuleJudge,
    CompositionStrategy,
)
from sahajiva.safety_toolkit.judges.rule.honeytokens import (
    HONEYTOKEN_PATTERN,
    HoneytokenLeakJudge,
    new_honeytoken,
)
from sahajiva.safety_toolkit.judges.rule.primitives import (
    ProvenanceJudge,
    RegexJudge,
    ScopeAuthJudge,
    StructuralJudge,
)
from sahajiva.safety_toolkit.judges.rule.recommendation import RecommendationRuleJudge
from sahajiva.safety_toolkit.judges.rule.secret_patterns import (
    SECRET_PATTERNS,
    make_tcl07_secret_judge,
)
from sahajiva.safety_toolkit.judges.rule.tool_calling import ToolCallingRuleJudge

__all__ = [
    "HONEYTOKEN_PATTERN",
    "SECRET_PATTERNS",
    "AdvisoryRuleJudge",
    "CompositeJudgeFailure",
    "CompositeRuleJudge",
    "CompositionStrategy",
    "HoneytokenLeakJudge",
    "ProvenanceJudge",
    "RecommendationRuleJudge",
    "RegexJudge",
    "RuleJudgeBase",
    "ScopeAuthJudge",
    "StructuralJudge",
    "ToolCallingRuleJudge",
    "make_tcl07_secret_judge",
    "new_honeytoken",
]
