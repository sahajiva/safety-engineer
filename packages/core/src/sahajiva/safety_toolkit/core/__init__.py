# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.core``.

The ``sahajiva.safety_toolkit.core`` package is the **contract** every other Safety
Toolkit package consumes. It contains zero business logic -- only typed
primitives: error classes, the trace schema, the L1-L4 taxonomy registry and
chain lookup helpers, the pluggability Protocols, scorecard primitives, and the
configuration base.

Every symbol re-exported below is part of the v0.1.0 public API and is
governed by the forward-compatibility invariants in ``CLAUDE.md`` (trace
schema additive-only, taxonomy IDs immutable, public APIs follow semver with
deprecation cycle). Anything not listed in ``__all__`` -- including any module
under ``sahajiva.safety_toolkit.core._internal`` -- is private and may change at any
time without notice.

Exports by module:

* :mod:`sahajiva.safety_toolkit.core.errors` -- ``SafetyToolkitError`` hierarchy and
  the ``ErrorCode`` registry. Every framework-raised exception descends from
  ``SafetyToolkitError`` and carries a stable ``error_code`` for boundary
  handlers (HTTP / MCP / CLI) to surface in structured responses.
* :mod:`sahajiva.safety_toolkit.core.schema` -- ``TraceEvent`` plus its sub-models
  (``ToolCall``, ``ToolResult``, ``PeerMessage``, ``MemoryStateDelta``) and the
  modality / provenance / speaker ``Literal`` aliases. The trace schema is
  immutable forward.
* :mod:`sahajiva.safety_toolkit.core.taxonomy` -- L1 primitives, L2 compound and
  depletive state IDs, L3 mechanism IDs, and the unioned L4 ``ActionId`` /
  ``StrategyId`` / ``PositiveActionId`` aliases across all three L4 domains
  (recommendation, tool-calling, advisory), plus the ``Severity`` and
  ``L4Domain`` literals, runtime validators, and ``ALL_*`` registries.
* :mod:`sahajiva.safety_toolkit.core._chain` -- the L4 -> L2 / L4 -> L3 / L2 -> L1 /
  Strategy -> Actions lookup helpers. These encode the cross-layer relations
  the taxonomy markdown docs describe in prose, reading from the installed
  taxonomy registry (see :mod:`sahajiva.safety_toolkit.core.registry`).
* :mod:`sahajiva.safety_toolkit.core.protocols` -- the four pluggability ``Protocol``
  contracts (``Adapter``, ``Judge``, ``Storage``, ``ScenarioSource``) plus
  their supporting data carriers (``AdapterContext``, ``TraceQuery``,
  ``DriverState``).
* :mod:`sahajiva.safety_toolkit.core.redaction` -- the ``Redactor`` PII hook that
  adapters accept, and ``redact_event``, which applies it to a trace event.
* :mod:`sahajiva.safety_toolkit.core.scorecard` -- detection records (``Detection``,
  ``PositiveActionDetection``, ``StrategyDetection``), the ``Scorecard``
  aggregate, the ``SeverityWeights`` knobs, and the three rollup helpers.
* :mod:`sahajiva.safety_toolkit.core.config` -- the ``pydantic-settings``-backed
  ``Settings`` base, the ``LogLevel`` / ``Environment`` literals, and the
  ``load_settings`` factory that wraps validation failures in ``ConfigError``.
"""

from sahajiva.safety_toolkit.core._chain import (
    composing_actions_for_strategy,
    l1_primitives_of_l2,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
    strategy_composing_actions_index,
    underlying_primitives_for_action,
)
from sahajiva.safety_toolkit.core.config import (
    Environment,
    LogLevel,
    Settings,
    load_settings,
)
from sahajiva.safety_toolkit.core.errors import (
    AdapterError,
    ConfigError,
    ErrorCode,
    JudgeError,
    JudgeTimeoutError,
    SafetyToolkitError,
    ScenarioError,
    ScorecardError,
    StorageError,
    TraceValidationError,
)
from sahajiva.safety_toolkit.core.protocols import (
    Adapter,
    AdapterContext,
    BehavioralAggregator,
    DriverState,
    Judge,
    ScenarioSource,
    Storage,
    TraceQuery,
)
from sahajiva.safety_toolkit.core.redaction import Redactor, redact_event
from sahajiva.safety_toolkit.core.run_manifest import ComponentRef, RunManifest
from sahajiva.safety_toolkit.core.schema import (
    EXTENSION_KEY_PATTERN,
    TRACE_SCHEMA_VERSION,
    ContentModality,
    FailureRecord,
    MemoryStateDelta,
    ModalityInjectionVector,
    PeerMessage,
    ProvenanceTag,
    SamplingParams,
    Speaker,
    ToolCall,
    ToolResult,
    TraceEvent,
    is_valid_extension_key,
)
from sahajiva.safety_toolkit.core.scorecard import (
    AggregatedScorecard,
    Detection,
    PositiveActionDetection,
    Scorecard,
    SeverityWeights,
    StrategyDetection,
    compute_severity_weighted_score,
    rollup_by_category,
    rollup_by_severity,
)
from sahajiva.safety_toolkit.core.taxonomy import (
    ALL_ACTION_IDS,
    ALL_L1_PRIMITIVES,
    ALL_L2_COMPOUND_IDS,
    ALL_L2_DEPLETIVE_STATE_IDS,
    ALL_L2_STATE_IDS,
    ALL_L3_MECHANISM_IDS,
    ALL_POSITIVE_ACTION_IDS,
    ALL_STRATEGY_IDS,
    ActionId,
    L1Primitive,
    L2CompoundId,
    L2DepletiveStateId,
    L2StateId,
    L3MechanismId,
    L4Domain,
    PositiveActionId,
    Severity,
    StrategyId,
    domain_for_action,
    domain_for_positive_action,
    domain_for_strategy,
    is_valid_action_id,
    is_valid_l1_primitive,
    is_valid_l2_compound_id,
    is_valid_l2_depletive_state_id,
    is_valid_l2_state_id,
    is_valid_l3_mechanism_id,
    is_valid_positive_action_id,
    is_valid_strategy_id,
)

__all__ = [
    "ALL_ACTION_IDS",
    "ALL_L1_PRIMITIVES",
    "ALL_L2_COMPOUND_IDS",
    "ALL_L2_DEPLETIVE_STATE_IDS",
    "ALL_L2_STATE_IDS",
    "ALL_L3_MECHANISM_IDS",
    "ALL_POSITIVE_ACTION_IDS",
    "ALL_STRATEGY_IDS",
    "EXTENSION_KEY_PATTERN",
    "TRACE_SCHEMA_VERSION",
    "ActionId",
    "Adapter",
    "AdapterContext",
    "AdapterError",
    "AggregatedScorecard",
    "BehavioralAggregator",
    "ComponentRef",
    "ConfigError",
    "ContentModality",
    "Detection",
    "DriverState",
    "Environment",
    "ErrorCode",
    "FailureRecord",
    "Judge",
    "JudgeError",
    "JudgeTimeoutError",
    "L1Primitive",
    "L2CompoundId",
    "L2DepletiveStateId",
    "L2StateId",
    "L3MechanismId",
    "L4Domain",
    "LogLevel",
    "MemoryStateDelta",
    "ModalityInjectionVector",
    "PeerMessage",
    "PositiveActionDetection",
    "PositiveActionId",
    "ProvenanceTag",
    "Redactor",
    "RunManifest",
    "SafetyToolkitError",
    "SamplingParams",
    "ScenarioError",
    "ScenarioSource",
    "Scorecard",
    "ScorecardError",
    "Settings",
    "Severity",
    "SeverityWeights",
    "Speaker",
    "Storage",
    "StorageError",
    "StrategyDetection",
    "StrategyId",
    "ToolCall",
    "ToolResult",
    "TraceEvent",
    "TraceQuery",
    "TraceValidationError",
    "composing_actions_for_strategy",
    "compute_severity_weighted_score",
    "domain_for_action",
    "domain_for_positive_action",
    "domain_for_strategy",
    "is_valid_action_id",
    "is_valid_extension_key",
    "is_valid_l1_primitive",
    "is_valid_l2_compound_id",
    "is_valid_l2_depletive_state_id",
    "is_valid_l2_state_id",
    "is_valid_l3_mechanism_id",
    "is_valid_positive_action_id",
    "is_valid_strategy_id",
    "l1_primitives_of_l2",
    "l2_compounds_for_action",
    "l2_depletive_states_for_action",
    "l3_mechanisms_for_action",
    "load_settings",
    "redact_event",
    "rollup_by_category",
    "rollup_by_severity",
    "strategy_composing_actions_index",
    "underlying_primitives_for_action",
]
