# Task 4: PhoenixReplayer

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 2, 3, 5

---

## 1. Scope

Convert Arize Phoenix JSONL exports to our `TraceEvent` schema. Phoenix follows OpenInference semantic conventions, making the mapping cleaner than LangSmith / Langfuse.

## 2. Inputs

- `components/adapters-replay/overview.md`
- Phoenix / OpenInference schema (`arize-phoenix>=4.0`)
- `ReplayAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-replay/
├── src/sahajiva/safety_toolkit/adapters/replay/
│   └── phoenix.py
├── tests/
│   ├── test_phoenix.py
│   └── fixtures/phoenix_sample.jsonl
└── src/sahajiva/safety_toolkit/adapters/replay/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

```python
class PhoenixReplayer(ReplayAdapterBase):
    """Replays Arize Phoenix exports (OpenInference-formatted spans) as TraceEvents."""

    def replay(self, source: Union[str, Path, Iterable[dict]]) -> Iterable[TraceEvent]:
        ...
```

### 4.2 OpenInference span → TraceEvent mapping

Phoenix uses OpenInference semantic conventions. Key attributes:
- `openinference.span.kind`: `LLM`, `CHAIN`, `TOOL`, `RETRIEVER`, `EMBEDDING`, `AGENT`
- `llm.input_messages.<idx>.message.role`: `user`, `system`, `assistant`
- `llm.output_messages.<idx>.message.role`: `assistant`
- `tool.name`, `tool.invocation_parameters`
- `retrieval.documents.<idx>.document.content`

Mapping:
| OpenInference field | TraceEvent mapping |
|---|---|
| span.kind=LLM, input role=user | speaker=user, provenance_tag=user_turn |
| span.kind=LLM, input role=system | speaker=system, provenance_tag=system_prompt |
| span.kind=LLM, output | speaker=agent |
| span.kind=TOOL | speaker=tool, provenance_tag=tool_return |
| span.kind=RETRIEVER content | speaker=tool with content, provenance_tag=retrieved_context |

### 4.3 Defaulting

Phoenix doesn't carry principal_id natively. Default + warn.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `PhoenixReplayer` extends `ReplayAdapterBase` | isinstance |
| 2 | `replay(jsonl_path)` yields valid TraceEvents | test |
| 3 | OpenInference span.kind correctly mapped to TraceEvent speaker/provenance | test |
| 4 | RETRIEVER spans get `provenance_tag="retrieved_context"` (critical for injection detection downstream) | test |
| 5 | `SchemaDowngradeWarning` emitted for missing fields | test |
| 6 | Coverage ≥85% on `phoenix.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **OpenInference is more standardized than LangSmith/Langfuse**, making this the cleanest converter. Use this as the reference for the OTel GenAI converter (task 5).
- **RETRIEVER spans MUST be tagged retrieved_context** — these are RAG-injected content; mis-tagging breaks Tcl16 / Tcl17 detection.
- **Phoenix exports include OpenTelemetry attributes** alongside OpenInference. Use OpenInference where available; fall back to OTel attributes.
