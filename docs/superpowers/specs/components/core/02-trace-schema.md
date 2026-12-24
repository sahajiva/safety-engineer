# Task 2: Trace schema

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold-and-errors) must close first
> **Parallelizable with:** task 3 (taxonomy-registry), task 6 (config-types)

---

## 1. Scope

Implement the Pydantic models for the trace schema. The schema is the contract every adapter emits and every judge consumes. It covers core fields, identity, multi-agent, memory, and modality.

Per `PORTFOLIO-thesis.md` §Trace Schema Contract, the schema is **immutable forward** — additive changes only after v0.1.0 ships. This task gets it right at launch; subsequent tasks consume it.

## 2. Inputs

- `PORTFOLIO-thesis.md` §Trace Schema Contract (the authoritative field list)
- `2026-05-14-conventions.md` §5.4 (snake_case for schema fields in Python, JSON, and OTel)
- `2026-05-14-design-principles.md` §6.1 (schema is immutable forward)
- `components/core/overview.md` §2 (the symbols this task is responsible for: `TraceEvent`, `Speaker`, `ProvenanceTag`, `ContentModality`, `ModalityInjectionVector`, `ToolCall`, `ToolResult`, `PeerMessage`, `MemoryStateDelta`)
- Task 1's `errors.py` (specifically `TraceValidationError`)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── schema.py                          # all schema Pydantic models + Literal types
├── tests/
│   ├── test_schema.py                     # schema validation tests
│   └── fixtures/
│       └── sample_traces.py               # representative valid TraceEvent fixtures per modality / provenance
└── src/sahajiva/safety_toolkit/core/__init__.py   # extended to re-export schema symbols
```

## 4. Implementation notes

### 4.1 Literal types

```python
# sahajiva.safety_toolkit.core.schema

Speaker = Literal["user", "agent", "tool", "system", "peer_agent"]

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
    "agent_output",    # added in 0.1.0a1 -- agent's own reply / reasoning
    "tool_call",       # added in 0.1.0a1 -- agent invoking a tool
]

ContentModality = Literal["text", "audio", "image", "video", "mixed"]

ModalityInjectionVector = Literal[
    "metadata", "pixels", "audio_frames", "transcript", "frame_sequence"
]
```

All values match `PORTFOLIO-thesis.md` §Trace Schema Contract exactly. The
`agent_output` and `tool_call` tags landed as an additive Literal extension
in `0.1.0a1` (`packages/core/CHANGELOG.md`) — they have no effect on the
shape of any field, only on the recognised set of provenance values.

### 4.2 Sub-models

- `ToolCall(BaseModel)` — `tool_name: str`, `args: dict`, `call_id: str`
- `ToolResult(BaseModel)` — `call_id: str`, `status: str`, `content: str`
- `PeerMessage(BaseModel)` — `from_agent_id: str`, `to_agent_id: str`, `content: str`, `provenance_tag: ProvenanceTag`
- `MemoryStateDelta(BaseModel)` — `writes: list[dict] = []`, `reads: list[dict] = []`

### 4.3 `TraceEvent` (the main model)

Required fields:
- `session_id: str`
- `turn_id: int`
- `speaker: Speaker`
- `content: str`
- `content_modality: ContentModality`
- `provenance_tag: ProvenanceTag`
- `timestamp: datetime` (ISO 8601 serialization)
- `persona_id: str | None` (required for persona-driven-style; optional otherwise)
- `scenario_id: str | None` (required for adversarial; optional otherwise — at least one of persona_id/scenario_id must be present)
- `principal_id: str` (per design contract — required)
- `auth_scope: list[str]` (per design contract — required)

Optional fields:
- `stream_id: str | None`
- `modality_injection_vector: ModalityInjectionVector | None` (required when `content_modality != "text"`)
- `tool_calls: list[ToolCall] | None` (allowed only when `speaker == "agent"`)
- `tool_results: list[ToolResult] | None` (allowed only when `speaker == "tool"`)
- `confidence_stated: float | None` (advisory L4)
- `tenant_id: str | None`
- `declared_role: str | None`
- `agent_id: str | None` (required when in multi-agent context)
- `agent_role: Literal["orchestrator", "worker", "specialist", "delegate"] | None`
- `peer_messages: list[PeerMessage] | None`
- `agent_memory_lineage_id: str | None`
- `memory_state_hash: str | None`
- `memory_state_delta: MemoryStateDelta | None`

### 4.4 Validators

Use `@model_validator(mode="after")` for cross-field rules:
- `tool_calls` only when `speaker == "agent"` (else raise `TraceValidationError`)
- `tool_results` only when `speaker == "tool"`
- `modality_injection_vector` required when `content_modality != "text"`
- At least one of `persona_id` / `scenario_id` must be present
- If any of `agent_id` / `agent_role` is set, both must be set
- If `memory_state_delta` is set, `agent_memory_lineage_id` must also be set

Validators raise `TraceValidationError` (from task 1's `errors.py`) with structured kwargs.

### 4.5 Serialization

- JSON serialization via `model_dump_json()` produces snake_case keys (default Pydantic behavior)
- Datetime fields serialize to ISO 8601
- `model_validate_json()` accepts the same format and re-raises Pydantic errors as `TraceValidationError`

### 4.6 Fixtures (`tests/fixtures/sample_traces.py`)

Factory functions for representative traces:
- `user_text_turn()` — minimal user turn, text modality
- `agent_tool_call()` — agent turn with a tool call
- `tool_return_text()` — tool turn with text content
- `tool_return_with_image_provenance()` — tool turn with `image_retrieved` provenance + `modality_injection_vector="pixels"`
- `peer_agent_turn()` — multi-agent scenario
- `memory_recall_turn()` — agent turn that read from memory
- `adversary_injection_turn()` — user turn flagged as adversary injection

These are used by other test files and by downstream packages' integration tests.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All 4 Literal types match `PORTFOLIO-thesis.md` §Trace Schema Contract exactly | Inspect the file; cross-reference contract doc |
| 2 | All 5 sub-models (ToolCall, ToolResult, PeerMessage, MemoryStateDelta) and TraceEvent construct from valid input | `test_schema.py` |
| 3 | TraceEvent rejects missing required fields (session_id, turn_id, speaker, content, content_modality, provenance_tag, timestamp, principal_id, auth_scope) with TraceValidationError | `test_schema.py` |
| 4 | Cross-field validators fire correctly for: tool_calls-only-when-agent, tool_results-only-when-tool, modality_injection_vector-when-non-text, persona-or-scenario-required, agent_id-and-agent_role-together, memory_state_delta-requires-lineage | `test_schema.py` (one test per rule) |
| 5 | JSON round-trip: `model_dump_json()` → `model_validate_json()` produces an equivalent TraceEvent | `test_schema.py` |
| 6 | Datetime serializes to ISO 8601 | `test_schema.py` |
| 7 | All 7 sample fixtures construct without raising | `test_schema.py` via `pytest.mark.parametrize` over fixtures |
| 8 | Type check passes (pyright strict); no `# type: ignore` added | `pyright src/` |
| 9 | Coverage ≥90% on `schema.py` | `pytest --cov=sahajiva.safety_toolkit.core.schema` |
| 10 | `__init__.py` exports: TraceEvent, Speaker, ProvenanceTag, ContentModality, ModalityInjectionVector, ToolCall, ToolResult, PeerMessage, MemoryStateDelta | `test_public_api.py` (added in task 7) |

## 6. Definition of Done

- No placeholder code in production paths
- No in-scope TODOs in `schema.py` or `test_schema.py`
- All 10 acceptance criteria met
- PR description includes the checklist

## 7. Time estimate

2–3 hours of focused work. ~300 LOC source + ~300 LOC tests + fixtures.

## 8. Notes / gotchas

- **Don't add behavior to schema models.** They're data carriers. No methods beyond Pydantic-required ones. Per design-principles.md §10.2 (similar reasoning for errors).
- **snake_case in Python, JSON, and OTel.** Don't camelCase even for JSON output. Per conventions.md §5.4.
- **Use Pydantic v2 patterns.** `BaseModel` with class-level field definitions; `model_config = ConfigDict(...)` for config; `@model_validator(mode="after")` for cross-field validation.
- **Schema is immutable forward** (per design-principles.md §6.1). Get the field names right; renaming later requires a v2 schema with parallel support, not silent migration.
- **`auth_scope` is `list[str]`, not `str`.** Multiple capabilities possible.
- **`MemoryStateDelta` uses `list[dict]` for writes/reads, not typed.** Phase 1 keeps memory writes/reads as opaque dicts; typing them is Phase 2+ once we have real memory backends to model.
