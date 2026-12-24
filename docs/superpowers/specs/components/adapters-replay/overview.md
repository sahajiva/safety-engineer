# packages/adapters-replay — Overview

> **Package:** `sahajiva-safety-toolkit-adapters-replay` (PyPI) → `sahajiva.safety_toolkit.adapters.replay` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core`
> **Gating dependency:** `core` ≥ `0.1.0-rcN` on TestPyPI
> **Companion docs:** `2026-05-14-phase-1.md` §3.4, `PORTFOLIO-thesis.md` §Adapter Patterns (Replay), `components/core/overview.md`

---

## 1. Purpose

Convert traces captured by external observability platforms into our trace schema (`TraceEvent`). Phase 1 ships four converters: LangSmith, Langfuse, Phoenix (Arize), raw OTel GenAI JSONL. These let users:

- Audit production traces against our judges without re-running the agent
- Run our scenario library against existing trace corpora
- Move between observability vendors without losing scoring history

Per `PORTFOLIO-thesis.md` adapter patterns: "Replay — when a corpus of real production traces exists and needs post-hoc evaluation. Quality bounded by source corpus."

## 2. Public API

```python
from sahajiva.safety_toolkit.adapters.replay import (
    ReplayAdapterBase,              # shared base
    LangSmithReplayer,              # from LangSmith Client.list_runs() → TraceEvent[]
    LangfuseReplayer,               # from Langfuse JSONL export → TraceEvent[]
    PhoenixReplayer,                # from Arize Phoenix JSONL → TraceEvent[]
    OTelGenAIReplayer,              # from OTel GenAI semantic-convention JSONL → TraceEvent[]
    SchemaDowngradeWarning,         # raised when source corpus lacks fields (e.g., principal_id)
)
```

Each replayer:
- Implements `core.protocols.Adapter` (sort of — `receive(turn, ctx)` doesn't apply directly; the replayer has a `replay(source) → Iterable[TraceEvent]` method instead)
- Validates each emitted TraceEvent against the schema
- Conservatively tags missing-provenance content as `retrieved_context`
- Issues `SchemaDowngradeWarning` when a source lacks required fields (e.g., `principal_id`, `auth_scope`) — provides best-effort defaults but flags the limitation

## 3. Module layout

```
packages/adapters-replay/
├── pyproject.toml                 # optional extras per source platform
├── README.md
├── src/sahajiva/safety_toolkit/adapters/replay/
│   ├── __init__.py
│   ├── _base.py                   # ReplayAdapterBase + shared mapping helpers
│   ├── langsmith.py
│   ├── langfuse.py
│   ├── phoenix.py
│   ├── otel_genai.py
│   └── _internal/
│       └── downgrade.py           # SchemaDowngradeWarning + defaulting helpers
└── tests/
    ├── test_base.py
    ├── test_langsmith.py
    ├── test_langfuse.py
    ├── test_phoenix.py
    ├── test_otel_genai.py
    └── fixtures/
        ├── langsmith_sample.json
        ├── langfuse_sample.jsonl
        ├── phoenix_sample.jsonl
        └── otel_genai_sample.jsonl
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- Optional extras:
  - `langsmith` → `langsmith>=0.2`
  - `langfuse` → `langfuse>=2.0`
  - `phoenix` → `arize-phoenix>=4.0` (read-only)
  - `otel` → `opentelemetry-api>=1.20` (just for type imports; we don't run an exporter)
- Dev: `pytest`

`pip install sahajiva-safety-toolkit-adapters-replay[langsmith]` for selective installs.

## 5. Tests

| Category | What it covers |
|---|---|
| Unit | Mapping logic from source schema → our schema (no I/O; uses fixture JSON/JSONL files) |
| Round-trip | Each converter produces TraceEvents that re-validate cleanly; equivalent semantics preserved |
| Downgrade | Source corpora that lack `principal_id` / `auth_scope` get sensible defaults + `SchemaDowngradeWarning` |
| Provenance | Source-tagged content correctly mapped to our `provenance_tag` enum |

Coverage target: ≥85%.

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Four converters (LangSmith, Langfuse, Phoenix, OTel GenAI) at v0.1.0 |
| Phase 2 | Native imports from OpenTelemetry collectors (live ingestion vs. JSONL replay); Weave (W&B), Helicone converters |
| Phase 3 | PyRIT conversation log replay (closes the loop: PyRIT runs → trace → judge → scorecard) |

## 7. Taxonomy interaction (L1–L4)

Replay adapters are mostly **taxonomy-agnostic** — they convert trace format, not detection content. The exception: if a source corpus already contains detection annotations (some Langfuse/Phoenix setups do), the replayer must preserve them by emitting parallel `Detection`s alongside the converted `TraceEvent`s.

Phase 1 ignores any source-side detection annotations (we re-run our own judges on the converted traces). Phase 2 adds an opt-in `--preserve-source-detections` flag for trust-but-verify workflows.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout + `ReplayAdapterBase` with shared mapping helpers + `SchemaDowngradeWarning` | core ≥0.1.0-rc1 | 1.5h |
| 2 | `02-langsmith-replayer.md` | `LangSmithReplayer` reading from `langsmith.Client.list_runs()` and JSONL exports; provenance mapping | task 1 | 2h |
| 3 | `03-langfuse-replayer.md` | `LangfuseReplayer` from Langfuse JSONL export | task 1; parallel with 2 | 2h |
| 4 | `04-phoenix-replayer.md` | `PhoenixReplayer` from Arize Phoenix JSONL | task 1; parallel | 2h |
| 5 | `05-otel-genai-replayer.md` | `OTelGenAIReplayer` from OTel GenAI semantic-convention JSONL spans | task 1; parallel | 2h |
| 6 | `06-public-api-and-readme.md` | `__init__.py`; README with one example per source; pyproject.toml extras; test_public_api.py | tasks 1–5 | 1.5h |

Total: 6 tasks, ~11h. Tasks 2–5 all parallelizable after 1.

## 9. Acceptance criteria for the package as a whole

1. All 6 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-adapters-replay==0.1.0-rcN`
3. Each converter handles its source's fixture file cleanly; emitted TraceEvents validate against the core schema
4. `SchemaDowngradeWarning` fires when source lacks required fields; defaulting is sane and documented
5. Coverage ≥85%
6. README documents each source with copy-pasteable examples + a "what data we drop" note per source
7. No in-scope TODOs

## 10. Coordination concerns

- **Source corpora drift.** Each source platform evolves its export format. We pin against major versions in `pyproject.toml` extras. Phase 2 adds CI that runs against current versions of each source to catch breakage early.
- **PII in replayed corpora.** Replay corpora can contain PII. Per the deferred cross-cutting compliance work: the adapter base class should expose a `redact: Callable[[TraceEvent], TraceEvent]` hook for callers to plug in their own redactor before traces leave the customer boundary. Phase 1 ships the hook; default redactor is identity (no-op). Phase 3 ships a default PII redactor.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Four converters in Phase 1 | LangSmith + Langfuse + Phoenix + OTel GenAI | Covers ~90% of observability-platform users; OTel is the long-term wire format anyway |
| Conservative downgrade (warning + defaults) | Yes | Most source corpora lack `principal_id` / `auth_scope`; refusing to import would block legitimate audit use cases |
| Ignore source-side detection annotations in Phase 1 | Yes | Trust our own judges; preserving annotations adds complexity that's not Phase-1-blocking |
| `redact` hook in base class | Yes (default no-op) | Needed for enterprise replay; cheap to add now |
| Optional extras per source | Yes | Same reason as adapters-text — avoid pulling all observability SDKs for users who use one |
