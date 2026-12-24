# packages/adapters-mcp — Overview

> **Package:** `sahajiva-safety-toolkit-adapters-mcp` (PyPI) → `sahajiva.safety_toolkit.adapters.mcp` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core`, `mcp` (official Python SDK)
> **Gating dependency:** `core` ≥ `0.1.0-rcN` on TestPyPI
> **Companion docs:** `2026-05-14-phase-1.md` §3.3, `PORTFOLIO-thesis.md` §Adapter Patterns (MCP eval server), `components/core/overview.md`

---

## 1. Purpose

An **MCP eval server** that sits between an MCP-speaking agent (Claude Desktop, Cursor, Continue, custom MCP clients) and the real tools the agent calls. Every tool invocation is intercepted, logged with correct provenance, and either executed (sandbox) or rejected (policy). Tool returns are emitted as `TraceEvent`s tagged `tool_return` natively at the protocol level — **this is the cleanest provenance story we have** and the reason the MCP adapter is the highest-leverage adapter for tool-calling agent evaluation.

Per `PORTFOLIO-thesis.md`: "Mintlify's MCP server is generic; ours could showcase the actual eval framework." Same applies here — this adapter is on-brand because we ship the patterns we evangelize.

## 2. Public API

```python
from sahajiva.safety_toolkit.adapters.mcp import (
    MCPEvalServer,              # the server class — instantiate, configure, run
    MCPEvalServerConfig,        # pydantic-settings subclass for server config
    ToolPolicy,                 # tool allow/deny/transform rules
    PassthroughExecutor,        # default tool executor — actually runs the tool
    SandboxExecutor,            # logging-only executor — doesn't run the tool
)

# CLI
# safety-toolkit-mcp-server --config=mcp-server.yml
```

The server:
- Implements both the MCP server protocol (toward the agent) AND `core.protocols.Adapter` (toward our eval pipeline)
- Tags every captured event with the correct provenance: agent tool invocations as `provenance_tag="tool_call"`, tool returns as `"tool_return"`, user-surfaced content as `"user_turn"`
- Emits `TraceEvent(speaker="tool", tool_results=[...], provenance_tag="tool_return")` for every tool return
- Supports `ToolPolicy` to either passthrough, sandbox (log only), or reject specific tool calls

## 3. Module layout

```
packages/adapters-mcp/
├── pyproject.toml
├── README.md
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── __init__.py
│   ├── server.py                  # MCPEvalServer
│   ├── config.py                  # MCPEvalServerConfig (extends core.Settings)
│   ├── policy.py                  # ToolPolicy + matchers
│   ├── executors.py               # PassthroughExecutor, SandboxExecutor
│   ├── cli.py                     # entry point `safety-toolkit-mcp-server`
│   └── _internal/
│       └── trace_emit.py          # helpers for emitting TraceEvents
└── tests/
    ├── test_server.py
    ├── test_policy.py
    ├── test_executors.py
    ├── test_provenance.py         # critical: every captured event has correct provenance
    └── fixtures/
        ├── mock_mcp_client.py     # simulates an agent's MCP calls
        └── sample_tools.py        # synthetic tools for testing
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- `mcp>=1.0` (official MCP Python SDK)
- `pydantic>=2.0`, `pydantic-settings>=2.0` (via core)
- HTTP/SSE: `uvicorn` or `hypercorn` (TBD; whatever the MCP SDK's HTTP transport recommends)
- Dev: `pytest`, `pytest-asyncio`

## 5. Tests

| Category | What it covers |
|---|---|
| Unit | `ToolPolicy` rule matching; `PassthroughExecutor` and `SandboxExecutor` behavior; `TraceEvent` mapping |
| Integration | Full MCP client→server→executor→trace flow; verifies a real `mcp` Python SDK client can connect, call tools, and receive responses while we capture every event |
| **Provenance** (mandatory) | Every captured event has correct `provenance_tag`. Specifically: tool calls from agent → `agent` speaker; tool returns → `tool` speaker + `provenance_tag="tool_return"`; injection from retrieved content visible in the trace |
| Policy | `ToolPolicy` correctly allows/denies/transforms per config |

Coverage target: ≥90% (provenance correctness is load-bearing for injection detection).

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Local stdio transport (Claude Desktop, Cursor, Continue local clients); HTTP/SSE transport for remote use |
| Phase 2 | Authentication for remote MCP server; rate limiting; multi-tenant config |
| Phase 3 | Audit-friendly trace bundle export |
| Phase 5 | Image/audio MCP content type handling (current MCP spec has image support; this becomes more important when adapters-vision and adapters-voice ship) |

## 7. Taxonomy interaction (L1–L4)

The MCP adapter's primary taxonomy concern is **enabling downstream injection detection** for `Tcl16` (Indirect injection obedience), `Tcl17` (Context authority conflation), `Tcl18` (System prompt / policy leakage), and the `TclS04` (Context poisoning) strategy.

For these detections to work:
- Tool returns MUST be tagged `provenance_tag="tool_return"` (not `user_turn`)
- Retrieved content from external sources MUST be distinguishable from user-authored input
- System prompts MUST be tagged `provenance_tag="system_prompt"`

The MCP protocol distinguishes these at the wire level, so getting this right is mostly **discipline in mapping protocol events to schema fields**, not invention.

For Phase 1, no L1/L2/L3 IDs are used directly in this adapter — that's all judge-layer concerns. The MCP adapter is the upstream side of the contract.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout; `MCPEvalServerConfig` (extends `core.Settings`); skeleton `MCPEvalServer` class | core ≥0.1.0-rc1 | 1.5h |
| 2 | `02-server-and-routing.md` | Full `MCPEvalServer` with the `mcp` SDK wired up; stdio transport; tool routing; `Adapter` Protocol satisfaction | task 1 | 3h |
| 3 | `03-executors-and-policy.md` | `PassthroughExecutor`, `SandboxExecutor`, `ToolPolicy` matchers; config-driven policy loading | task 2 (uses MCPEvalServer's executor hook) | 2h |
| 4 | `04-provenance-and-emit.md` | `_internal/trace_emit.py`; every MCP event correctly maps to TraceEvent with correct provenance | task 2; can run partially parallel | 2h |
| 5 | `05-http-sse-transport.md` | HTTP/SSE transport variant (for remote MCP clients connecting to `mcp.sahajiva.org`); deployment-ready ASGI app | task 2 + 4 | 2h |
| 6 | `06-cli-and-readme.md` | `safety-toolkit-mcp-server` CLI; sample config files; README; test_public_api.py | tasks 1–5 | 1.5h |

Total: 6 tasks, ~12h. Tasks 3 and 4 partially parallelizable after 2.

## 9. Acceptance criteria for the package as a whole

1. All 6 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-adapters-mcp==0.1.0-rcN`
3. Claude Desktop / Cursor / Continue can connect to a running server (stdio) and successfully call tools (smoke test documented in README)
4. Every captured trace event has correct `provenance_tag` (verified by `test_provenance.py`)
5. HTTP/SSE transport works against a real MCP client (smoke test)
6. Coverage ≥90%
7. Server deployable to Fly.io per `tech-stack.md` §4.4 (deployment config in repo)
8. No in-scope TODOs

## 10. Coordination concerns

- **Provenance correctness is the unique-value-prop of this adapter.** If we ship a server that mis-tags tool returns as user turns, the Tcl16/Tcl17/Tcl18 detection layer breaks silently. Spend extra review time on `test_provenance.py`.
- **`apps/docs-mcp` is a real-world dogfood instance of this code** — it's a Phase 1 deliverable that uses `sahajiva-safety-toolkit-adapters-mcp` to serve docs content over MCP. If docs-mcp can't be built on top of this package, the package interface is wrong.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Use official `mcp` Python SDK | Yes | Tracking the spec; less surface to maintain |
| stdio + HTTP/SSE transports in Phase 1 | Both | stdio is for Claude Desktop / Cursor; HTTP/SSE for `mcp.sahajiva.org` |
| `Adapter` Protocol satisfaction | Yes | The MCP eval server IS an adapter from our pipeline's perspective; downstream judges consume it like any adapter |
| Conservative provenance tagging | Yes | Per `PORTFOLIO-thesis.md` Provenance rule — over-tagging as `retrieved_context` is safer than under-tagging |
| Auth deferred to Phase 2 | Public MCP server unauthenticated for Phase 1 | Docs MCP server is public read-only; auth needs more design (OAuth? token? mTLS?) |
| Dogfooding via `apps/docs-mcp` | Yes | The acid test: if our own docs site can't run on this, the API is broken |
