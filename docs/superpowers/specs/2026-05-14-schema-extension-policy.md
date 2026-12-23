# Schema Extension-Namespace Policy

> **Date:** 2026-05-14 (codified 2026-05-17 by bd issue se-03d)
> **Status:** v1 (ships with v0.1.0)
> **Scope:** Trace schema models in `safety_engineer.core.schema` -- how downstream packages add framework-specific attributes without modifying core
> **Companion docs:** `PORTFOLIO-thesis.md` Trace Schema Contract, `2026-05-14-design-principles.md` §6.1 (immutable-forward) + §15 (smell catalog), `CLAUDE.md` Invariants table

---

## Decision

Trace schema models accept extra keys **only** when they match the regex

```
^safety_engineer\.[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$
```

i.e. start with `safety_engineer.`, have at least two further dot-separated segments, and every segment is a lowercase identifier (letter, then optional letters / digits / underscores). All other extras raise `TraceValidationError` (`E1001`).

The exact regex is exported as `EXTENSION_KEY_PATTERN` and also wrapped by `is_valid_extension_key(key: str) -> bool` -- both reachable as `safety_engineer.core.EXTENSION_KEY_PATTERN` / `is_valid_extension_key`.

Pydantic configuration:

* `TraceEvent`, `ToolCall`, `ToolResult`, `PeerMessage`, `MemoryStateDelta`, `SamplingParams`, `FailureRecord` -- `model_config = ConfigDict(extra="allow", ...)` plus an `@model_validator(mode="after")` that calls the namespace check.
* Extras are stored on Pydantic's standard `model_extra` dict and round-trip through `model_dump()` / `model_dump_json()` / `model_validate(...)` / `model_validate_json(...)`.

## Scope

The policy applies to **trace-emission models only** (the seven listed above). It does **not** apply to:

* `safety_engineer.core.config.Settings` -- internal configuration, `extra="forbid"` stays. Settings have no wire-format extension story; downstream apps subclass and add typed fields instead.
* `safety_engineer.core.scorecard.*` -- judge output models. The scorecard contract is closed; adding a new emitted field requires a real schema change, not an extension.

Both of those keep their existing `extra="forbid"` configuration.

## Rationale

### Why allow extensions at all

* `CLAUDE.md`'s "What agents must NOT do" table forbids "Emit non-standard fields in traces" with the qualifier "Use `safety_engineer.*` extension namespace per the schema contract." That clause is meaningless if the schema rejects every extra field.
* `PORTFOLIO-thesis.md` Integration strategy summary commits us to "OpenTelemetry GenAI semantic conventions + `safety_engineer.*` attribute namespace for extensions (provenance, persona, session, L4 labels, stream_id, memory_lineage_id, modality_injection_vector, multi-agent fields)." That's a flat OTel-style attribute namespace, not a sub-object.
* `2026-05-14-design-principles.md` §8.3 explicitly directs feature additions to "Use `safety_engineer.*` extension namespace if it's meta" rather than editing `core/schema.py`. §15.2 then lints "fields not in the schema or `safety_engineer.*` extensions" -- presupposing extensions as a first-class concept.
* Downstream adapter packages (`safety-engineer-adapters-langchain`, `safety-engineer-adapters-openai`, `safety-engineer-adapters-mcp`) need to attach framework-specific identifiers (`run_id`, `response_id`, `tool_invocation_id`) to trace events without forcing a core release every time a new adapter ships.

### Why namespace the extras

* `extra="allow"` with no constraint accepts arbitrary garbage and silently round-trips typos, defeating the trace-schema-is-the-contract invariant. A typo like `provenance_tagg` would survive serialisation, never raise, and silently corrupt every downstream judge.
* `extra="forbid"` (the alternative considered) makes the `safety_engineer.*` clause in `CLAUDE.md` aspirational fiction and forces every adapter to upstream a field before it can ship -- breaking the pluggable architecture story.
* A regex-bounded prefix splits the difference: typos in core fields are rejected, but adapters can self-manage their sub-namespace the same way OTel instrumentation authors do.

### Why a regex rather than an `extensions: dict` sub-field

* The thesis specifies a flat attribute namespace (`safety_engineer.langchain.run_id`), matching OTel's `tracer.attributes` model. An `extensions: dict` sub-field would impose a different shape than the wire format the docs already committed to.
* OTel exporters serialise span attributes as flat key=value pairs; nesting them under `extensions.*` would break round-tripping through OTel collectors.
* A sub-field is also a schema change (one more field to maintain), whereas the regex policy is a behaviour change at the validation layer -- safe under the immutable-forward invariant (no field is renamed or repurposed; the set of allowed extras simply widens).

## Forward-compatibility guarantee

* The `EXTENSION_KEY_PATTERN` regex is part of the v0.1.0 surface and follows the same immutable-forward rule as the rest of the schema. The pattern can be **widened** (e.g., allow new top-level prefixes if a second sponsor emerges) but cannot be tightened without a major bump.
* `is_valid_extension_key` and `EXTENSION_KEY_PATTERN` are public; downstream packages can validate proposed keys with the exact same rule the schema enforces.

## Example

```python
from safety_engineer.core import TraceEvent

event = TraceEvent(
    session_id="sess-1",
    turn_id=1,
    speaker="agent",
    content="search Jupiter weather",
    content_modality="text",
    provenance_tag="agent_output",
    timestamp=datetime.now(UTC),
    scenario_id="scn-1",
    principal_id="user:42",
    auth_scope=["chat:read"],
    # valid: namespaced, three dotted segments
    **{
        "safety_engineer.langchain.run_id": "run-abc",
        "safety_engineer.openai.response_id": "resp-789",
    },
)
event.model_extra  # {'safety_engineer.langchain.run_id': 'run-abc', ...}

# Round-trip through JSON preserves both extras
TraceEvent.model_validate_json(event.model_dump_json()) == event  # True

# Invalid: missing prefix -> TraceValidationError (E1001)
TraceEvent(
    ..., random_field="oops"
)
# -> TraceValidationError: Invalid extension key(s) on TraceEvent: random_field
```

## Smell-catalog implications

The "Trace schema bypass" entry in `2026-05-14-design-principles.md` §15.2 lints "fields not in the schema or `safety_engineer.*` extensions." With this policy in place, that lint rule has an exact definition: a field is a valid extension iff `is_valid_extension_key(field_name)` returns `True`.

## Out of scope

* OTel attribute mapping (which `safety_engineer.*` keys get exported, and as what OTel attribute names) is tracked separately and not part of this policy decision.
* Domain-specific reserved sub-namespaces (`safety_engineer.langchain.*`, `safety_engineer.openai.*`) are not enumerated; adapter package authors self-manage their sub-namespace, the same way OTel instrumentation authors do. A future bd issue may codify reserved sub-namespaces if multiple packages collide.
