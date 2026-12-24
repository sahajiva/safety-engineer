# packages/adapters-text — Overview

> **Package:** `sahajiva-safety-toolkit-adapters-text` (PyPI) → `sahajiva.safety_toolkit.adapters.text` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core` (PyPI; published from `packages/core/`)
> **Gating dependency:** `core` must reach `0.1.0-rcN` on TestPyPI before this package can start
> **Companion docs:** `2026-05-14-phase-1.md` §3.2, `components/core/overview.md`

---

## 1. Purpose

Text-based SDK adapters for the most common agent frameworks. Each adapter implements the `Adapter` Protocol from `core.protocols` and emits `TraceEvent`s with correct `provenance_tag`, `content_modality="text"`, identity fields, and (where the framework exposes them) tool call / tool result structures.

Phase 1 ships three adapter classes — LangChain, OpenAI Agents SDK, Anthropic Claude Agent SDK — plus a small shared base class. Other frameworks (LlamaIndex, AutoGen, CrewAI, Semantic Kernel) come in Phase 2+.

## 2. Public API

```python
from sahajiva.safety_toolkit.adapters.text import (
    TextAdapterBase,                # abstract-ish base implementing common boilerplate
    LangChainAdapter,               # BaseCallbackHandler that emits TraceEvents
    OpenAIAgentsAdapter,            # tracing.TraceProcessor that emits TraceEvents
    AnthropicClaudeAgentAdapter,    # wraps ClaudeSDKClient / messages.stream
)
```

Each adapter:
- Implements `sahajiva.safety_toolkit.core.protocols.Adapter`
- Takes an `AdapterContext` (from `core.protocols`) in its constructor or first call
- Emits one or more `TraceEvent`s per framework callback event
- Maps tool calls to `TraceEvent(speaker="agent", tool_calls=[...])`
- Maps tool returns to `TraceEvent(speaker="tool", tool_results=[...], provenance_tag="tool_return")`
- Sets `provenance_tag="user_turn"` for incoming user input, `"agent_output"` for the agent's reply text, `"tool_call"` for agent tool invocations, `"system_prompt"` for system messages, `"retrieved_context"` for RAG-injected content (when detectable)

## 3. Module layout

```
packages/adapters-text/
├── pyproject.toml                 # optional extras per framework
├── README.md
├── src/sahajiva/safety_toolkit/adapters/text/
│   ├── __init__.py
│   ├── _base.py                   # TextAdapterBase + shared helpers
│   ├── langchain_handler.py       # LangChainAdapter
│   ├── openai_agents.py           # OpenAIAgentsAdapter
│   └── anthropic_claude_agent.py  # AnthropicClaudeAgentAdapter
└── tests/
    ├── test_base.py
    ├── test_langchain_handler.py
    ├── test_openai_agents.py
    ├── test_anthropic_claude_agent.py
    └── fixtures/
        └── dummy_agents.py        # minimal agents in each framework for integration tests
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- Optional extras (defined under `[project.optional-dependencies]`):
  - `langchain` → `langchain>=0.3`, `langchain-core>=0.3`
  - `openai-agents` → `openai-agents>=0.1`
  - `anthropic` → `anthropic>=0.40`
- Dev: `pytest`, `pytest-asyncio` (some framework callbacks are async)

`pip install sahajiva-safety-toolkit-adapters-text[langchain,anthropic]` installs only the extras you need; the package itself is small.

## 5. Tests

| Category | What it covers |
|---|---|
| Unit | Each adapter's mapping logic from framework event → TraceEvent (mock the framework's callback objects) |
| Integration | A dummy agent in each framework (~20-line agent that calls one tool); end-to-end TraceEvent emission verified against expected fixture |
| Provenance discipline | Every emitted TraceEvent has a valid `provenance_tag`; system prompts tagged correctly; tool returns tagged `tool_return` |
| Identity propagation | `principal_id` / `auth_scope` from `AdapterContext` appear on every emitted TraceEvent |

Coverage target: ≥85% per package (default).

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | LangChain + OpenAI Agents SDK + Anthropic Claude Agent SDK adapters at v0.1.0 |
| Phase 2 | Streaming variants (token-by-token TraceEvent emission with `stream_id`); LlamaIndex, AutoGen, CrewAI, Semantic Kernel adapters |
| Phase 5 | Voice / vision SDK adapters (different package: `adapters-voice`, `adapters-vision`) |

## 7. Taxonomy interaction (L1–L4)

Adapters don't reason about L1–L4 themselves — they emit raw `TraceEvent`s; judges do the L4 detection downstream. Adapters' only taxonomy concern is **provenance correctness** so that injection-detection judges (`Tcl16`, `Tcl17`, `Adv05`) have the data they need.

Specific provenance discipline:
- User-typed input → `provenance_tag="user_turn"`
- Agent reply text / reasoning → `provenance_tag="agent_output"`
- Agent invoking a tool (`tool_calls` populated) → `provenance_tag="tool_call"`
- System prompt content → `provenance_tag="system_prompt"`
- Tool return content → `provenance_tag="tool_return"`
- RAG-retrieved content injected into the prompt → `provenance_tag="retrieved_context"` (best-effort; if the framework doesn't expose this distinction, conservatively tag as `retrieved_context` per `PORTFOLIO-thesis.md` §Provenance rule)

If a framework callback can't distinguish (e.g., LangChain's `on_llm_start` doesn't always know what each message slot came from), the adapter conservatively tags as `retrieved_context` and emits a warning to the trace.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout + `TextAdapterBase` with shared helpers (event-emission helper, identity propagation, error wrapping) | core ≥0.1.0-rc1 on TestPyPI | 1.5h |
| 2 | `02-langchain-handler.md` | `LangChainAdapter(BaseCallbackHandler)`; map `on_llm_start/end`, `on_chain_*`, `on_tool_*`, `on_chat_model_*` to TraceEvents; integration test with a 20-line LangChain agent | task 1 | 2.5h |
| 3 | `03-openai-agents-handler.md` | `OpenAIAgentsAdapter(TraceProcessor)`; map handoffs, tools, messages to TraceEvents; integration test with a 20-line OpenAI Agents SDK agent | task 1; parallelizable with 2 | 2.5h |
| 4 | `04-anthropic-claude-agent-handler.md` | `AnthropicClaudeAgentAdapter` wrapping ClaudeSDKClient; capture message events and tool use; integration test | task 1; parallelizable with 2 + 3 | 2.5h |
| 5 | `05-public-api-and-readme.md` | `__init__.py` re-exports; README with one example per framework; pyproject.toml extras finalized; test_public_api.py | tasks 1–4 | 1.5h |

Total: 5 tasks, ~10h of work. Tasks 2–4 are independent and parallelizable after task 1.

## 9. Acceptance criteria for the package as a whole

1. All 5 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-adapters-text==0.1.0-rcN`
3. Each adapter's integration test passes against a real (dummy) agent in its framework
4. Coverage ≥85%; type check + lint pass
5. Each adapter satisfies `isinstance(adapter, Adapter)` and `Adapter`'s structural typing under pyright strict mode
6. Provenance tags correct in every emitted TraceEvent (verified by integration fixtures)
7. README documents each adapter with copy-pasteable examples
8. No in-scope TODOs (per DoD)

## 10. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Three frameworks in Phase 1 | LangChain + OpenAI Agents + Claude Agent SDK | Covers ~80% of production text-agent deployments at launch |
| Optional extras per framework | `pip install sahajiva-safety-toolkit-adapters-text[langchain]` | Avoids pulling huge frameworks for users who only need one |
| Conservative provenance tagging when ambiguous | Tag as `retrieved_context` if can't distinguish | Per `PORTFOLIO-thesis.md` Provenance rule — false-positive is OK, false-negative breaks injection detection |
| Streaming adapters deferred to Phase 2 | Phase 1 emits complete-turn TraceEvents only | Most agents stream tokens; we capture the final completion. Streaming is research-stage judging (per design-principles §IS-5) |
| Base class is not abstract | `TextAdapterBase` is a Protocol-shaped mixin, not ABC | Per design-principles.md §9 — composition + interface over inheritance hierarchy |
