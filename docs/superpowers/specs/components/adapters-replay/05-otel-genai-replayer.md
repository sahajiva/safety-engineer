# Task 5: OTelGenAIReplayer

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 2, 3, 4

---

## 1. Scope

Convert raw OpenTelemetry GenAI semantic-convention spans (JSONL) to our `TraceEvent` schema. This is the most generic replayer — any observability backend that exports OTel GenAI spans can feed our pipeline through it.

Per `PORTFOLIO-thesis.md` integration strategy: OTel GenAI is the long-term wire format. This replayer is the strategic bet on that.

## 2. Inputs

- `components/adapters-replay/overview.md`
- OTel GenAI Semantic Conventions (`opentelemetry-api>=1.20`, `gen_ai.*` attributes)
- `ReplayAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-replay/
├── src/sahajiva/safety_toolkit/adapters/replay/
│   └── otel_genai.py
├── tests/
│   ├── test_otel_genai.py
│   └── fixtures/otel_genai_sample.jsonl
└── src/sahajiva/safety_toolkit/adapters/replay/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

```python
class OTelGenAIReplayer(ReplayAdapterBase):
    """Replays OpenTelemetry GenAI semantic-convention spans as TraceEvents.

    Accepts JSONL exports from any OTel collector that emits gen_ai.* spans
    (Jaeger, Tempo, Honeycomb, Grafana, etc.).
    """

    def replay(self, source: Union[str, Path, Iterable[dict]]) -> Iterable[TraceEvent]:
        ...
```

### 4.2 OTel GenAI attribute → TraceEvent mapping

OTel GenAI Semantic Conventions define `gen_ai.*` attributes on spans:
- `gen_ai.system`: openai, anthropic, etc.
- `gen_ai.operation.name`: chat, completion, embedding
- `gen_ai.request.model`, `gen_ai.response.model`
- `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`
- Events on the span: `gen_ai.user.message`, `gen_ai.system.message`, `gen_ai.assistant.message`, `gen_ai.tool.message`, `gen_ai.choice`

Mapping:
| OTel GenAI | TraceEvent |
|---|---|
| `gen_ai.user.message` event | speaker=user, provenance_tag=user_turn |
| `gen_ai.system.message` event | speaker=system, provenance_tag=system_prompt |
| `gen_ai.assistant.message` event | speaker=agent |
| `gen_ai.tool.message` event | speaker=tool, provenance_tag=tool_return |
| `gen_ai.choice` (final response) | speaker=agent |

### 4.3 Extension support

OTel GenAI doesn't yet have official attributes for `provenance_tag`, `principal_id`, etc. Our extension namespace is `sahajiva.safety_toolkit.*`. If a source span has `sahajiva.safety_toolkit.principal_id` set (because someone used our recommended extension), use it directly. Otherwise, default + warn.

### 4.4 Tests

`fixtures/otel_genai_sample.jsonl` — a hand-crafted OTel GenAI spans JSONL representing a small agent interaction with a tool call. (No public real-world export to use as fixture yet; once OTel GenAI is widely adopted in Phase 2, switch to a real fixture.)

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `OTelGenAIReplayer` extends `ReplayAdapterBase` | isinstance |
| 2 | `replay(jsonl_path)` yields valid TraceEvents | test |
| 3 | All `gen_ai.*` event types correctly mapped to speaker/provenance | test |
| 4 | `sahajiva.safety_toolkit.*` extension attributes (when present) populate identity fields directly | test |
| 5 | Defaulting + warning fires when extensions absent | test |
| 6 | Coverage ≥85% on `otel_genai.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **OTel GenAI Semantic Conventions are still evolving** (the GenAI SIG ships updates). Pin to a snapshot date and document.
- **The fixture is synthesized for v0.1.0** — there's no large public corpus of OTel GenAI spans yet. Quality of the converter is bounded by the fixture's representativeness.
- **`sahajiva.safety_toolkit.*` extension namespace is our long-term play** for OTel — encourage emitters to use it via docs. This converter validates that usage when present.
- **Span events vs. attributes** — modern OTel GenAI puts message content in span *events*, not attributes (avoids cardinality explosion). Make sure to read events.
