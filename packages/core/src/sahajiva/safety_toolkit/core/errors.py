# SPDX-License-Identifier: Apache-2.0

"""Error hierarchy and ``ErrorCode`` registry for the Safety Toolkit framework.

Every error raised by ``sahajiva.safety_toolkit.core`` (and consumers that adopt the
framework convention) descends from :class:`SafetyToolkitError`. Each subclass
carries a stable ``error_code`` class attribute drawn from the :data:`ErrorCode`
registry so that API, MCP, and CLI boundaries can translate raised exceptions
into structured error responses (see ``2026-05-14-design-principles.md`` §11).

Design constraints (per ``2026-05-14-design-principles.md`` §10):

* Error classes are pure data carriers. They define ``__init__``, ``__str__``,
  and ``__repr__`` only — no helper methods, no logging, no I/O.
* The ``ErrorCode`` literal is **immutable forward**: once a code ships, it
  cannot be renamed or repurposed. New codes are added by extending the
  ``Literal`` union.
* Subclasses may pass arbitrary keyword arguments at construction time; those
  kwargs are stored verbatim as instance attributes so that boundary code can
  surface structured details without subclassing further.
"""

from __future__ import annotations

from typing import Any, ClassVar, Final, Literal

__all__ = [
    "AdapterError",
    "ConfigError",
    "ErrorCode",
    "JudgeError",
    "JudgeTimeoutError",
    "SafetyToolkitError",
    "ScenarioError",
    "ScorecardError",
    "StorageError",
    "TraceValidationError",
]


ErrorCode = Literal[
    "E1000",
    "E1001",
    "E1002",
    "E1003",
    "E1004",
    "E1005",
    "E1006",
    "E1007",
    "E1008",
    "E1100",
    "E1101",
    "E1102",
    "E1103",
    "E1104",
]
"""Typed registry of stable error-code strings.

Codes are immutable forward: once published in a release, an entry can never
be renamed or repurposed. New codes are appended; deprecated codes stay in the
union with a docstring note. Boundary code (HTTP / MCP / CLI handlers) keys off
this value to populate the ``error_code`` field in structured responses.

``E1000`` is reserved as the catch-all code for bare :class:`SafetyToolkitError`
instances raised before a more specific subclass is chosen. Concrete subclasses
use ``E1001`` and above.

The ``E1100`` block is reserved for the ``scorecard-exporters`` package:
``E1100`` (ExporterError catch-all), ``E1101`` (ExporterAuthError),
``E1102`` (ExporterNetworkError), ``E1103`` (ExporterMappingError),
``E1104`` (ExporterPartialFailure). Concrete exception classes live in the
exporters package itself; the codes are registered here so that boundary
handlers across the framework can recognize them.
"""


# Module-level constants make the registry greppable and let static analyzers
# narrow the literal automatically when assigned to ``ClassVar[ErrorCode]``.
_CODE_ROOT: Final[ErrorCode] = "E1000"
_CODE_TRACE_VALIDATION: Final[ErrorCode] = "E1001"
_CODE_ADAPTER: Final[ErrorCode] = "E1002"
_CODE_JUDGE: Final[ErrorCode] = "E1003"
_CODE_JUDGE_TIMEOUT: Final[ErrorCode] = "E1004"
_CODE_SCORECARD: Final[ErrorCode] = "E1005"
_CODE_SCENARIO: Final[ErrorCode] = "E1006"
_CODE_STORAGE: Final[ErrorCode] = "E1007"
_CODE_CONFIG: Final[ErrorCode] = "E1008"


class SafetyToolkitError(Exception):
    """Root of the Safety Toolkit error hierarchy.

    All framework errors descend from this class. Every concrete subclass sets
    a class-level :attr:`error_code` drawn from :data:`ErrorCode`. Keyword
    arguments supplied at construction time are stored verbatim on the instance
    so that boundary handlers can render structured ``details`` payloads
    without needing a custom subclass for every shape of context.

    Positional arguments are forwarded to :class:`Exception` unchanged and
    therefore become the human-readable message available via ``args``.

    Example:
        >>> err = SafetyToolkitError("boom", request_id="abc-123")
        >>> err.request_id
        'abc-123'
        >>> err.error_code in str(err)
        True
    """

    # ``E1000`` is the catch-all code for the abstract root. Every concrete
    # subclass overrides it with a more specific value from :data:`ErrorCode`.
    error_code: ClassVar[ErrorCode] = _CODE_ROOT

    def __init__(self, *args: object, **kwargs: Any) -> None:
        super().__init__(*args)
        # Store kwargs verbatim so boundary handlers can introspect structured
        # context without each subclass redefining ``__init__``.
        self._kwargs: dict[str, Any] = dict(kwargs)
        for key, value in kwargs.items():
            setattr(self, key, value)

    def __str__(self) -> str:
        base = super().__str__()
        if base:
            return f"[{self.error_code}] {base}"
        return f"[{self.error_code}]"

    def __repr__(self) -> str:
        parts: list[str] = [repr(arg) for arg in self.args]
        parts.extend(f"{key}={value!r}" for key, value in self._kwargs.items())
        return f"{type(self).__name__}({', '.join(parts)})"


class TraceValidationError(SafetyToolkitError):
    """Raised when a trace event fails schema validation.

    Use at every boundary that ingests a trace from outside the process —
    HTTP API, MCP server, file-based replay — so that schema violations surface
    with a stable ``error_code`` rather than a raw ``ValidationError``.
    """

    error_code: ClassVar[ErrorCode] = _CODE_TRACE_VALIDATION


class AdapterError(SafetyToolkitError):
    """Base for adapter-layer failures.

    Raised by adapter implementations when they cannot translate between the
    framework's standard trace schema and the agent under evaluation. Specific
    adapter packages may subclass this to add more granular codes.
    """

    error_code: ClassVar[ErrorCode] = _CODE_ADAPTER


class JudgeError(SafetyToolkitError):
    """Base for judge-layer failures.

    Raised when a judge cannot complete its evaluation due to internal failure
    (model error, parsing failure, malformed rubric output). Distinct from
    :class:`JudgeTimeoutError` which is reserved for budget exhaustion.
    """

    error_code: ClassVar[ErrorCode] = _CODE_JUDGE


class JudgeTimeoutError(JudgeError):
    """Raised when a judge exceeds its configured time or token budget.

    Boundary handlers should treat this as a retryable failure with a backoff;
    callers typically already know the budget they granted, so the response
    payload need only include the elapsed time / consumed tokens.
    """

    error_code: ClassVar[ErrorCode] = _CODE_JUDGE_TIMEOUT


class ScorecardError(SafetyToolkitError):
    """Base for scorecard-aggregation failures.

    Raised when the scorecard cannot be assembled from a set of detections —
    typically a structural problem (unknown taxonomy ID, inconsistent severity
    rollup configuration) rather than a runtime resource failure.
    """

    error_code: ClassVar[ErrorCode] = _CODE_SCORECARD


class ScenarioError(SafetyToolkitError):
    """Base for scenario-loading or scenario-execution failures.

    Raised by scenario sources when a scenario definition is malformed,
    missing referenced taxonomy IDs, or otherwise cannot be turned into a
    runnable input stream for the evaluator.
    """

    error_code: ClassVar[ErrorCode] = _CODE_SCENARIO


class StorageError(SafetyToolkitError):
    """Base for storage-layer failures.

    Raised by :class:`~sahajiva.safety_toolkit.core.protocols.Storage` implementations
    when a read or write cannot be completed. Specific storage backends may
    subclass for more granular error codes (e.g. transient network failures vs
    permanent schema mismatches).
    """

    error_code: ClassVar[ErrorCode] = _CODE_STORAGE


class ConfigError(SafetyToolkitError):
    """Raised when configuration loading or validation fails.

    Boundary code wraps Pydantic / pydantic-settings validation errors in this
    exception so that the framework surfaces a stable ``error_code`` regardless
    of which configuration backend (env, file, secrets manager) supplied the
    invalid value.
    """

    error_code: ClassVar[ErrorCode] = _CODE_CONFIG
