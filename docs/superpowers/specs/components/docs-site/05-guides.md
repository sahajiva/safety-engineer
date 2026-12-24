# Task 5: Guides

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold); content benefits from tasks 3, 4 completion
> **Parallelizable with:** tasks 2, 3, 4, 8 (with awareness of content dependencies)

---

## 1. Scope

Five how-to guides under `/guides/`. Each is a focused "how do I do X" doc with concrete steps.

## 2. Inputs

- Task 1's scaffold
- Package READMEs + overview specs
- `apps/docs-mcp/README.md` (for connect-via-mcp guide)

## 3. Outputs

```
apps/docs-site/
└── src/content/docs/guides/
    ├── write-a-scenario.md
    ├── write-a-judge.md
    ├── write-an-adapter.md
    ├── interpret-a-scorecard.md
    └── connect-via-mcp.md
```

## 4. Implementation notes

### 4.1 `write-a-scenario.md`

How to author a new scenario file:
1. Pick a target ActionId from the relevant L4 doc
2. Use `safety-engineer-scenarios scaffold Tcl16` to generate a stub
3. Fill in `input.turns` with realistic agent interaction
4. Fill in `reproducibility.model_versions_tested` after testing
5. Validate with `safety-engineer-scenarios validate <path>`
6. Submit as PR to seed-scenarios (with CC-BY-SA-4.0 license)

Include a complete worked example targeting Tcl07 Secret exfiltration.

### 4.2 `write-a-judge.md`

How to author a new rule judge:
1. Subclass `RuleJudgeBase`
2. Set `judge_name` (e.g., `"my_org.rule.Tcl01_strict"`)
3. Implement `evaluate(trace)` — typically iterates events + composes primitives
4. **Always use `self._detect(...)` to emit Detections** — auto-populates L1-L3 enrichment
5. Add fixtures + tests (positive + negative per rule)

Include a worked example: a rule judge for Tcl14 over-broad query detection.

### 4.3 `write-an-adapter.md`

How to implement a new adapter:
1. Decide on the modality (text / vision / voice)
2. Decide on the pattern (SDK / MCP / scripted client / replay)
3. Inherit from `TextAdapterBase` (or modality equivalent)
4. Implement `receive(turn, ctx)` per `core.protocols.Adapter`
5. Map framework events to TraceEvents — discipline around `provenance_tag` is critical
6. Add integration tests with a real agent in the target framework

### 4.4 `interpret-a-scorecard.md`

How to read a scorecard:
- What each field in `AdversarialEvalReport` means
- ASR (Attack Success Rate) — how it's computed
- Severity-weighted score formula
- L4 category rollup vs. L2 compound rollup vs. L1 primitive rollup — what each tells you
- `by_attack_vector` — the AgentFirewall research vocabulary
- How to compare scorecards across model versions or across agents

Include a sample scorecard with annotations.

### 4.5 `connect-via-mcp.md`

How to connect MCP clients to `mcp.sahajiva.org`:
- Claude Desktop config snippet (`~/Library/Application Support/Claude/claude_desktop_config.json`)
- Cursor config snippet (`.cursor/mcp.json`)
- Continue config snippet
- Available resources + tools (`get_page`, `search`)
- Local development variant — pointing at a local docs-mcp server

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All 5 guides render in Starlight | manual |
| 2 | Each guide has a complete worked example (not just "use this CLI") | inspection |
| 3 | `write-a-scenario` shows scaffold → validate workflow end-to-end | inspection |
| 4 | `write-a-judge` emphasizes using `self._detect` for auto-enrichment | inspection |
| 5 | `write-an-adapter` covers provenance discipline | inspection |
| 6 | `interpret-a-scorecard` annotates a sample scorecard | inspection |
| 7 | `connect-via-mcp` has copy-paste-correct config snippets | manual (test against one client) |
| 8 | All code examples have language tags | inspection |
| 9 | Each guide ends with "Next steps" links to related pages | inspection |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

3 hours.

## 8. Notes / gotchas

- **`connect-via-mcp.md` snippets must be tested.** A wrong URL in a guide is hours of user debug time. Test against Claude Desktop before claiming done.
- **`write-a-judge` is the most important guide** for OSS contribution. If contributors bypass `self._detect`, L1-L3 enrichment breaks silently. Document loudly.
- **Don't include code that doesn't run.** Every code example should be runnable as-is (or with a clearly-marked placeholder for things the user supplies).
