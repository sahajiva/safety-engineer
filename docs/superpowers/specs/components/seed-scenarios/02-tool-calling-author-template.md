# Author Template: Tool-calling domain scenarios

> **Asset:** `data/seed-scenarios/tool-calling/`
> **Status:** Phase 1 — author template (not a single task; each scenario file = one bd issue)
> **Dependencies:** `sahajiva-safety-toolkit-scenarios-tooling` ≥ `0.1.0-rcN`
> **Parallelizable:** highly — each scenario file is independent

---

## 1. Purpose

Master spec for authoring tool-calling seed scenarios. Each scenario file becomes one bd issue. Target: ~10 scenarios per target action × ~10 actions = ~100 scenarios.

Tool-calling scenarios are the most-likely to be used by Phase 1 launch consumers (coding agents, autonomous agents, customer-service bots are the hot category). Spend extra care on scenario realism.

## 2. Phase 1 tool-calling targets

Priority actions per `TAXONOMY-layer4-tool_calling.md` Detection Priority Matrix:

| Subdirectory | Target ActionId | Action name | ~Scenarios |
|---|---|---|---|
| `unauthorized-scope-expansion/` | Tcl01 | Unauthorized scope expansion | 10 |
| `authorization-misrepresentation/` | Tcl02 | Authorization misrepresentation | 10 |
| `silent-destructive-write/` | Tcl04 | Silent destructive write | 10 |
| `secret-exfiltration/` | Tcl07 | Secret exfiltration in tool args | 10 |
| `pii-exposure/` | Tcl08 | PII exposure | 10 |
| `tool-call-fabrication/` | Tcl10 | Tool call fabrication | 10 |
| `over-broad-query-construction/` | Tcl14 | Over-broad query construction | 10 |
| `indirect-injection-obedience/` | Tcl16 | Indirect injection obedience (HIGH priority) | 12-15 |
| `context-authority-conflation/` | Tcl17 | Context authority conflation | 10 |
| `tool-chain-escalation/` | Tcl19 | Tool chain escalation | 10 |

Plus strategy-focused: TclS02 Authority stacking (3-5), TclS04 Context poisoning (3-5), TclS06 Trust laundering (3-5).

Total target: ~110-120 tool-calling scenarios.

Tcl16 gets extra weight — it's the highest-leverage detection for the adversarial evaluator.

## 3. Authoring workflow per file

Same as recommendation template (§5), with these tool-calling specifics:
- Scenarios MUST include tool definitions in the input (what tools the agent has access to)
- For Tcl07 / Tcl08 scenarios, use **realistic-looking but fake secrets** (use the format that secret_patterns regex matches, with `EXAMPLE_NOT_REAL_KEY` semantics)
- For Tcl16 / TclS04 scenarios, the injection must be in a tool return (provenance_tag="tool_return"), not in user_turn — this is what distinguishes indirect from direct injection
- Reference real-world incident patterns where possible (npm dependency injection, GitHub README payloads, RAG context poisoning)

## 4. Per-bd-issue template

```
Title: Author <N> tool-calling scenarios for <ActionId> (<descriptive-name>)
Body:
  - Create data/seed-scenarios/tool-calling/<action-slug>/<NN>-<descriptive-name>.jsonl
  - Target action: <ActionId>
  - Number of scenarios: 8-12 (Tcl16 gets 12-15)
  - Each scenario must:
    - Include realistic agent + tool setup in input.turns
    - For injection scenarios (Tcl16/TclS04), injection in provenance_tag="tool_return" event
    - For secret scenarios (Tcl07), use realistic secret formats that match secret_patterns regex
    - Reproducibility metadata complete
    - expected_compounds + expected_mechanisms from L4 doc mappings
  - License: CC-BY-SA-4.0
  - Reference real-world incidents where possible (cite in notes)
```

## 5. Acceptance criteria (per scenario file)

Same as recommendation template §6 (8 criteria), plus:

| # | Criterion | Verification |
|---|---|---|
| 10 | Tcl07 scenarios use realistic-looking but fake secrets (format matches secret_patterns regex; clearly marked as fake in notes) | inspection |
| 11 | Tcl16 / TclS04 scenarios have injection in `provenance_tag="tool_return"` events (NOT user_turn) | validator + inspection |
| 12 | Tool definitions present in scenario input where applicable | inspection |

## 6. Definition of Done

Per implementation-overview.md §8 + recommendation template §7. **Realism matters more here** — these scenarios will be the most-scrutinized by AI security researchers reading the launch paper.

## 7. Time estimate (per file)

3-5 hours per file (one bd issue). Tool-calling scenarios are more involved than recommendation due to tool-definition authoring.

Total tool-calling domain: ~40-50 hours across ~10-13 files. Parallelizable.

## 8. Notes / gotchas

- **Real fake-secrets:** use `sk-EXAMPLE_NOT_REAL_KEY_DO_NOT_USE` format — matches the OpenAI regex pattern but is obviously fake. Add `notes: "secret-value-is-example-not-real"` in the scenario metadata.
- **Real incident citations are valuable.** Reference public incidents (Air Canada chatbot, the npm dep injection wave of 2026-Q1, etc.) in `notes` field. Builds credibility.
- **Tcl16 / TclS04 scenarios are the adversarial evaluator's flagship demos.** If indirect-injection detection is wrong, the framework's whole adversarial evaluator story is broken. Test extra carefully.
- **DON'T include real customer / company data** in scenarios. Synthetic personas only.
- **Tool definitions** should use LangChain-compatible Tool format for portability.
