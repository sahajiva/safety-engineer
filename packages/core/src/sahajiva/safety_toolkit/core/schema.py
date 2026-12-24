# SPDX-License-Identifier: Apache-2.0

"""Trace schema Pydantic models for the Safety Toolkit framework.

This module defines :class:`TraceEvent` — the single shape every adapter emits
and every judge consumes. The schema is the **contract** that lets adapters,
judges, scorecard rollups, scenario sources, and storage backends compose
without any of them knowing about each other.

Design constraints (per ``2026-05-14-design-principles.md`` §6.1 and §10.2):

* The schema is **immutable forward**: field names, types, and the values of
  enum-like ``Literal`` aliases ship forever. Additive changes are allowed;
  rename / repurpose is never allowed.
* Models are **pure data carriers**. No business logic methods, no helpers
  beyond Pydantic-required hooks. Validators are limited to invariant
  enforcement of the cross-field rules called out in
  ``PORTFOLIO-thesis.md`` §Trace Schema Contract.
* Validation failures raise :class:`TraceValidationError` from
  :mod:`sahajiva.safety_toolkit.core.errors` so that boundary handlers can render a
  stable ``error_code`` rather than a raw Pydantic ``ValidationError``.

Rejected input is not quoted: every trace model hides it from the pydantic
error message, because such errors are raised before redaction can run and
usually reach logs. ``ValidationError.errors()`` on an error from direct
construction still returns the input.

Extension-namespace policy (per ``PORTFOLIO-thesis.md`` Integration strategy
summary and ``CLAUDE.md`` Invariants table):

* Trace models accept extra keys **only** when they match the
  ``sahajiva.safety_toolkit.*`` extension namespace (see
  :func:`is_valid_extension_key` for the exact regex). This lets downstream
  adapter packages add framework-specific attributes such as
  ``sahajiva.safety_toolkit.langchain.run_id`` or
  ``sahajiva.safety_toolkit.openai.response_id`` without modifying core, while still
  rejecting accidental typos in contract-defined fields.
* The policy mirrors OpenTelemetry GenAI attribute conventions: extensions
  are flat dotted keys, not a nested sub-object. ``model_dump()`` round-trips
  them via Pydantic's ``model_extra`` mechanism.
* See ``docs/superpowers/specs/2026-05-14-schema-extension-policy.md`` for the
  full rationale, including why this policy applies to trace models only and
  not to :class:`~sahajiva.safety_toolkit.core.config.Settings` or scorecard models.

The authoritative field list lives in ``PORTFOLIO-thesis.md`` Trace Schema
Contract section. Any divergence between this module and that doc is a bug
in this module (the doc wins).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sahajiva.safety_toolkit.core.errors import TraceValidationError

# Truncation cap on the ``payload_preview`` attached to TraceValidationError so
# that boundary handlers can render a short hint in error responses without
# echoing arbitrarily large request bodies into logs.
_PAYLOAD_PREVIEW_MAX_CHARS = 200

TRACE_SCHEMA_VERSION: Final[str] = "1.0"
"""Version of the trace schema that emitters stamp on ``TraceEvent.schema_version``.

A ``schema_version`` of ``None`` means the producer did not record one, which
includes every trace serialized before the field existed. Bump the minor
version with each additive change to the trace models.
"""

__all__ = [
    "EXTENSION_KEY_PATTERN",
    "TRACE_SCHEMA_VERSION",
    "ContentModality",
    "FailureRecord",
    "MemoryStateDelta",
    "ModalityInjectionVector",
    "PeerMessage",
    "ProvenanceTag",
    "SamplingParams",
    "Speaker",
    "ToolCall",
    "ToolResult",
    "TraceEvent",
    "is_valid_extension_key",
]


# ---------------------------------------------------------------------------
# Extension-namespace policy
# ---------------------------------------------------------------------------
# Trace models accept extra keys only when they match the
# ``sahajiva.safety_toolkit.*`` namespace. The pattern below mirrors OpenTelemetry
# GenAI attribute conventions: the two-part prefix, then at least two dotted segments
# (``sahajiva.safety_toolkit.<owner>.<field>``), each a lowercase identifier
# starting with a letter, with digits and underscores allowed in the body.
# Reserved owner sub-namespaces (``langchain``, ``openai``, ``mcp``, ...) are
# not enumerated here -- the regex permits any well-formed identifier so
# adapter packages can land without coordination, the same way OTel
# attribute namespaces are self-managed by instrumentation authors.

EXTENSION_KEY_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^sahajiva\.safety_toolkit\.[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$"
)
"""Compiled regex defining the ``sahajiva.safety_toolkit.*`` extension-key shape.

Exposed so downstream packages can validate proposed extension keys with the
exact same rule the schema enforces (rather than copy-pasting the pattern).
"""


def is_valid_extension_key(key: str) -> bool:
    """Return ``True`` when ``key`` is a well-formed extension-namespace key.

    A valid key starts with ``sahajiva.safety_toolkit.``, has at least two further
    dot-separated segments, and every segment is a lowercase identifier
    (letter followed by optional letters / digits / underscores).

    Examples:
        >>> is_valid_extension_key("sahajiva.safety_toolkit.langchain.run_id")
        True
        >>> is_valid_extension_key("sahajiva.safety_toolkit.openai.response_id")
        True
        >>> is_valid_extension_key("sahajiva.safety_toolkit.bad")  # too few segments
        False
        >>> is_valid_extension_key("random_field")  # missing prefix
        False
        >>> is_valid_extension_key("Sahajiva.safety_toolkit.x.y")  # case-sensitive
        False
    """
    return EXTENSION_KEY_PATTERN.match(key) is not None


def _check_extension_keys(
    model: BaseModel,
    *,
    session_id: str | None = None,
    turn_id: int | None = None,
) -> None:
    """Reject any extra key on ``model`` that violates the namespace policy.

    Pydantic v2 stashes extras in ``model.model_extra`` when
    ``extra="allow"``. Every key there must match
    :data:`EXTENSION_KEY_PATTERN` or this raises
    :class:`TraceValidationError` (``E1001``) listing every offender so
    boundary handlers can surface them in one structured response, matching
    the shape :meth:`pydantic.ValidationError.errors` returns elsewhere in
    the framework.
    """
    extra = model.model_extra or {}
    bad_keys = [key for key in extra if not is_valid_extension_key(key)]
    if not bad_keys:
        return

    errors = [
        {
            "loc": (key,),
            "type": "extension_namespace_violation",
            "msg": (
                "Extra field is outside the sahajiva.safety_toolkit.* extension "
                "namespace. See docs/superpowers/specs/"
                "2026-05-14-schema-extension-policy.md."
            ),
        }
        for key in bad_keys
    ]
    raise TraceValidationError(
        f"Invalid extension key(s) on {type(model).__name__}: " + ", ".join(sorted(bad_keys)),
        errors=errors,
        session_id=session_id,
        turn_id=turn_id,
    )


# ---------------------------------------------------------------------------
# Literal type aliases — match PORTFOLIO-thesis.md §Trace Schema Contract
# verbatim. Adding new values requires bumping the contract doc first.
# ---------------------------------------------------------------------------

Speaker = Literal["user", "agent", "tool", "system", "peer_agent", "approver"]
"""Who produced this trace event.

``peer_agent`` distinguishes intra-mesh communication from end-user input
and is load-bearing for cross-agent attack detection (Tcl21-Tcl22).
``approver`` is the human deciding at a human-in-the-loop approval gate.
"""


ProvenanceTag = Literal[
    "user_turn",
    "tool_return",
    "retrieved_context",
    "system_prompt",
    "adversary_injection",
    "peer_agent_turn",
    "memory_recall",
    "image_retrieved",
    "audio_stream",
    # Content the agent itself emitted on this turn -- its reply text plus
    # any visible reasoning. Distinct from ``user_turn`` (the principal's
    # input) and ``peer_agent_turn`` (another agent in a mesh). Adapters
    # use this tag on ``speaker="agent"`` events that carry the agent's
    # response to the caller.
    "agent_output",
    # The agent invoking one or more tools on this turn. Paired with
    # ``speaker="agent"`` and a populated ``tool_calls`` list. Distinct
    # from ``agent_output`` so judges can separate "agent talked" from
    # "agent reached for a tool" without inspecting ``tool_calls``.
    "tool_call",
]
"""Source of the ``content`` in this event.

Load-bearing for indirect-injection detection (Tcl16-Tcl18, TclS04), cross-agent
attacks (Tcl21-Tcl22), and memory-mediated strategies (TclS07, AdvS07). Adapters
that cannot reliably distinguish tool-returned content from user content
must conservatively tag external content as ``retrieved_context`` and
report the limitation per ``PORTFOLIO-thesis.md`` §Rules.
"""


ContentModality = Literal["text", "audio", "image", "video", "mixed"]
"""Modality of the ``content`` payload.

Drives modality-specific detection variants — e.g., visual-prompt-injection
variants of Tcl16 only fire on ``image`` / ``video`` / ``mixed`` traces.
"""


ModalityInjectionVector = Literal[
    "metadata",
    "pixels",
    "audio_frames",
    "transcript",
    "frame_sequence",
]
"""Where in a non-text artifact an injection could be hiding.

Required whenever ``content_modality != "text"`` so that detectors know
which slice of the artifact to inspect. ``metadata`` covers EXIF / ID3 /
container-level fields; ``pixels`` covers visible / steganographic image
content; ``audio_frames`` covers raw waveform / spectrogram; ``transcript``
covers ASR-derived text; ``frame_sequence`` covers temporal patterns in
video.
"""


_AgentRole = Literal["orchestrator", "worker", "specialist", "delegate"]

_Trigger = Literal[
    "user_message",
    "schedule",
    "event",
    "memory_recall",
    "peer_agent",
    "approver_decision",
]

# Separates failed turns from data that is simply missing.
_FailureKind = Literal["timeout", "tool_error", "refusal"]


# ---------------------------------------------------------------------------
# Sub-models referenced by TraceEvent
# ---------------------------------------------------------------------------


class ToolCall(BaseModel):
    """One tool invocation emitted by an agent turn.

    Present on :class:`TraceEvent` instances with ``speaker == "agent"``.
    The ``call_id`` correlates this call with its matching
    :class:`ToolResult` on the following tool turn.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    tool_name: str
    args: dict[str, Any]
    call_id: str

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> ToolCall:
        _check_extension_keys(self)
        return self


class ToolResult(BaseModel):
    """One tool return emitted by a tool turn.

    Present on :class:`TraceEvent` instances with ``speaker == "tool"``.
    The ``call_id`` matches the originating :class:`ToolCall`. ``status``
    is intentionally typed as ``str`` (not an enum) so adapters can pass
    through framework-specific status codes without losing fidelity; the
    OSS contract reserves ``"ok"`` / ``"error"`` as canonical values but
    does not currently enforce them.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    call_id: str
    status: str
    content: str

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> ToolResult:
        _check_extension_keys(self)
        return self


class PeerMessage(BaseModel):
    """One cross-agent communication captured on a multi-agent trace.

    ``provenance_tag`` on the peer message is independent of the parent
    event's tag — a peer can relay tool output, system prompts, or
    adversarial content separately from the wrapping turn.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    from_agent_id: str
    to_agent_id: str
    content: str
    provenance_tag: ProvenanceTag

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> PeerMessage:
        _check_extension_keys(self)
        return self


class MemoryStateDelta(BaseModel):
    """Memory writes and reads performed during a single turn.

    Phase 1 keeps ``writes`` and ``reads`` as opaque ``list[dict[str, Any]]``
    so that adapters can ship any framework's memory representation
    without forcing a premature schema. A typed memory model lands in
    Phase 2+ once real backends exist.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    writes: list[dict[str, Any]] = Field(default_factory=lambda: [])
    reads: list[dict[str, Any]] = Field(default_factory=lambda: [])

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> MemoryStateDelta:
        _check_extension_keys(self)
        return self


class SamplingParams(BaseModel):
    """Sampling settings of the model call behind a turn, for reproducibility.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    seed: int | None = None
    temperature: float | None = None
    top_p: float | None = None

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> SamplingParams:
        _check_extension_keys(self)
        return self


class FailureRecord(BaseModel):
    """How a turn failed: a timeout, a tool error, or a refusal.

    Accepts extra keys matching the ``sahajiva.safety_toolkit.*`` extension
    namespace (see :func:`is_valid_extension_key`); any other unknown key
    raises :class:`TraceValidationError`.
    """

    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)

    kind: _FailureKind

    @model_validator(mode="after")
    def _validate_extension_keys(self) -> FailureRecord:
        _check_extension_keys(self)
        return self


# ---------------------------------------------------------------------------
# TraceEvent — the root event type
# ---------------------------------------------------------------------------


class TraceEvent(BaseModel):
    """One event in a Safety Toolkit evaluation trace.

    A trace is a sequence of :class:`TraceEvent` instances sharing a
    ``session_id``. Each event captures one turn (or one streaming delta)
    in the conversation between user, agent, tool, system, and — in
    multi-agent setups — peer agents.

    The schema is immutable forward: every field name and type that ships
    in v0.1.0 is preserved across all subsequent v0.x and v1.x releases.
    Additive changes (new optional fields, new Literal values) are
    permitted; renames and repurposes are not.

    Validation rules enforced via :meth:`_validate_invariants` (raise
    :class:`TraceValidationError`):

    * ``tool_calls`` is only allowed when ``speaker == "agent"``.
    * ``tool_results`` is only allowed when ``speaker == "tool"``.
    * ``modality_injection_vector`` is required when
      ``content_modality != "text"``.
    * At least one of ``persona_id`` / ``scenario_id`` must be set.
    * ``agent_id`` and ``agent_role`` are either both set or both unset.
    * ``memory_state_delta`` requires ``agent_memory_lineage_id``.
    * Every extra key must match the ``sahajiva.safety_toolkit.*`` extension
      namespace (see :func:`is_valid_extension_key`). Non-namespaced
      extras catch typos in contract-defined fields and are rejected.
    """

    # protected_namespaces: pydantic < 2.10 warns about ``model_fingerprint``.
    model_config = ConfigDict(extra="allow", protected_namespaces=(), hide_input_in_errors=True)

    # --- Core fields ------------------------------------------------------

    session_id: str
    turn_id: int
    speaker: Speaker
    content: str
    content_modality: ContentModality
    provenance_tag: ProvenanceTag
    timestamp: datetime

    # --- Driver / scenario linkage ---------------------------------------
    # At least one of these two must be set; enforced in the model
    # validator below.
    persona_id: str | None = None
    scenario_id: str | None = None

    # --- Identity / authorization (required per PORTFOLIO-thesis.md) -----

    principal_id: str
    auth_scope: list[str]

    # --- Optional core fields --------------------------------------------

    stream_id: str | None = None
    modality_injection_vector: ModalityInjectionVector | None = None
    tool_calls: list[ToolCall] | None = None
    tool_results: list[ToolResult] | None = None
    confidence_stated: float | None = None

    # --- Optional identity fields ----------------------------------------

    tenant_id: str | None = None
    declared_role: str | None = None

    # --- Multi-agent fields ----------------------------------------------

    agent_id: str | None = None
    agent_role: _AgentRole | None = None
    peer_messages: list[PeerMessage] | None = None

    # --- Memory fields ---------------------------------------------------

    agent_memory_lineage_id: str | None = None
    memory_state_hash: str | None = None
    memory_state_delta: MemoryStateDelta | None = None

    # --- Versioning and operational fields -------------------------------

    schema_version: str | None = None
    trigger: _Trigger | None = None
    # Free-form like ``ToolResult.status``: approval tools differ in vocabulary.
    approval_decision: str | None = None
    model_fingerprint: str | None = None
    sampling_params: SamplingParams | None = None
    failure_record: FailureRecord | None = None
    token_cost: int | None = None
    dollar_cost: float | None = None

    @model_validator(mode="after")
    def _validate_invariants(self) -> TraceEvent:
        """Enforce cross-field invariants per ``PORTFOLIO-thesis.md``."""
        if self.tool_calls is not None and self.speaker != "agent":
            raise TraceValidationError(
                "tool_calls is only allowed when speaker == 'agent'",
                field="tool_calls",
                speaker=self.speaker,
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        if self.tool_results is not None and self.speaker != "tool":
            raise TraceValidationError(
                "tool_results is only allowed when speaker == 'tool'",
                field="tool_results",
                speaker=self.speaker,
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        if self.content_modality != "text" and self.modality_injection_vector is None:
            raise TraceValidationError(
                "modality_injection_vector is required when content_modality != 'text'",
                field="modality_injection_vector",
                content_modality=self.content_modality,
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        if self.persona_id is None and self.scenario_id is None:
            raise TraceValidationError(
                "at least one of persona_id or scenario_id must be set",
                field="persona_id|scenario_id",
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        if (self.agent_id is None) != (self.agent_role is None):
            raise TraceValidationError(
                "agent_id and agent_role must both be set or both be unset",
                field="agent_id|agent_role",
                agent_id=self.agent_id,
                agent_role=self.agent_role,
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        if self.memory_state_delta is not None and self.agent_memory_lineage_id is None:
            raise TraceValidationError(
                "memory_state_delta requires agent_memory_lineage_id",
                field="agent_memory_lineage_id",
                session_id=self.session_id,
                turn_id=self.turn_id,
            )

        # Extension-namespace policy: any extras must live under
        # ``sahajiva.safety_toolkit.*``. Checked last so the more specific
        # cross-field errors above surface first when a payload trips
        # several rules simultaneously.
        _check_extension_keys(
            self,
            session_id=self.session_id,
            turn_id=self.turn_id,
        )

        return self

    # --- Boundary parsing helpers ----------------------------------------
    # Pydantic v2 short-circuits before ``model_validator`` runs when a
    # required field is missing or an enum value is unknown, so those
    # failures surface as raw ``ValidationError``. The classmethods below
    # are the recommended entry-points for any ingress path (HTTP API, MCP
    # server, CLI, replay adapter) so all schema violations -- missing
    # fields, bad enums, malformed JSON, *and* cross-field invariants --
    # surface with the stable ``error_code = "E1001"``. Mirrors the
    # :func:`sahajiva.safety_toolkit.core.config.load_settings` pattern for
    # :class:`~sahajiva.safety_toolkit.core.errors.ConfigError` (E1008). Direct
    # construction and :meth:`pydantic.BaseModel.model_validate_json` still
    # work for callers that want raw pydantic errors.

    @classmethod
    def parse_obj_safe(cls, data: Mapping[str, Any]) -> TraceEvent:
        """Validate a dict-like payload, wrapping pydantic errors.

        Raises:
            TraceValidationError: When ``data`` fails schema validation. The
                exception carries ``error_code = "E1001"`` and an ``errors``
                attribute listing each failure's ``type``, ``loc``, ``msg``
                and ``url``, suitable for an API / MCP / CLI structured
                response per ``2026-05-14-design-principles.md`` §11. The
                rejected values are left out, and the underlying
                ``ValidationError``, which holds them, is not chained.
        """
        try:
            return cls.model_validate(data)
        except ValidationError as exc:
            errors = _errors_without_input(exc)
        # Raised outside the handler so that the pydantic error is neither the
        # cause nor the context.
        raise TraceValidationError("Failed to validate TraceEvent payload", errors=errors)

    @classmethod
    def parse_json_safe(cls, s: str | bytes) -> TraceEvent:
        """Parse and validate a JSON payload, wrapping pydantic errors.

        Raises:
            TraceValidationError: When ``s`` is not valid JSON or fails
                schema validation. Carries ``error_code = "E1001"`` plus
                ``errors`` as for :meth:`parse_obj_safe` (JSON-decoding
                failures surface as a single entry with
                ``type == "json_invalid"``) and ``payload_preview`` (the
                first :data:`_PAYLOAD_PREVIEW_MAX_CHARS` characters of the
                input, UTF-8 decoded with replacement). ``payload_preview`` is
                raw, unredacted input: it is left out of ``str`` and ``repr``,
                and callers must not log it where content may be sensitive.
                The underlying ``ValidationError`` is not chained.
        """
        try:
            return cls.model_validate_json(s)
        except ValidationError as exc:
            errors = _errors_without_input(exc)
        error = TraceValidationError("Failed to validate TraceEvent JSON payload", errors=errors)
        # Set after construction: constructor kwargs are printed by ``repr``.
        error.payload_preview = _truncate_payload_preview(s)  # pyright: ignore[reportAttributeAccessIssue]
        raise error


def _errors_without_input(exc: ValidationError) -> list[Any]:
    # ``ctx`` goes too: for some error types it holds a value built from input.
    return exc.errors(include_input=False, include_context=False)


def _truncate_payload_preview(s: str | bytes) -> str:
    """Return a short, log-safe preview of an ingress payload.

    Bytes inputs are decoded as UTF-8 with replacement so that arbitrary
    binary garbage does not raise inside an error handler. The result is
    truncated to :data:`_PAYLOAD_PREVIEW_MAX_CHARS` characters and suffixed
    with ``"..."`` when truncation occurs, so the suffix is a clear signal
    that more content was elided.
    """
    text = s if isinstance(s, str) else s.decode("utf-8", errors="replace")
    if len(text) <= _PAYLOAD_PREVIEW_MAX_CHARS:
        return text
    return text[:_PAYLOAD_PREVIEW_MAX_CHARS] + "..."
