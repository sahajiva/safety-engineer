# Scorecard interpretability — design

> **Status:** Approved 2026-05-24. Implementation maps to bd issues filed under epic `se-pyl`.
> **Authors:** maintainers, design session 2026-05-24.

## Problem

A `safety-toolkit` evaluation produces a `Scorecard` — a Pydantic model of detections, severities, and rollups. Today there is no good way for a customer to do the thing they actually need to do: **look at one detection and understand which conversation turn broke which part of the L1-L4 taxonomy and why.**

The `/guides/interpret-a-scorecard/` doc is static prose. The `/reference/scorecard/` page documents the API. Neither lets a user load a real scorecard and click through.

## Goals

1. **Zero-setup path:** a stranger lands on the docs site, pastes a scorecard JSON, and sees a detection drilldown in their browser within 30 seconds. No backend, no install.
2. **Plug-into-your-stack path:** a customer with an existing observability backend (Langfuse, Phoenix, OTel-native tracing, deepeval) gets first-party exporters that translate `Scorecard` into the format their tools render natively.
3. **The signature drilldown:** for any detection, show the conversation turn that triggered it, the rule that fired, the **L4 → L3 → L2 → L1 chain** as a clickable hierarchy linking to `/concepts/<layer>/`, and a "why this severity" callout citing the escalation rule.
4. **Comparison view:** load two scorecards (model A vs model B, week-N vs week-N+1) and see the delta in ASR, severity counts, per-action breakdown. Click any delta to drill into which specific detections changed.

## Non-goals (Phase 1)

- No backend, no persistence (beyond URL fragment permalinks)
- No authentication, no per-user state
- No custom React component injection for vendor backends (Langfuse doesn't support it; not our job)
- No NeuroProbe mechanistic-interpretability views (Phase 2; deferred to a Streamlit/Gradio surface)
- No compliance auditor workflow
- No real-time eval streaming (load a saved Scorecard; do not eval live)

## Architecture

```
                    sahajiva-safety-toolkit-core
                          │
                          │ Scorecard, Detection, TraceEvent
                          │ (immutable data carriers; v0.1.0a1)
                          ▼
            ┌─────────────┴─────────────┐
            │                           │
            ▼                           ▼
  packages/scorecard-exporters/   apps/docs-site/src/components/
  (shared exporter contract)      ScorecardViewer (React island)
            │                           │
            │ Protocol: ScorecardExporter│ Renders single + comparison views
            │   export(scorecard, traces=None)
            │   -> ExportResult         │ No backend; client-side only
            │                           │
   ┌────────┼────────┬─────────┬─────────┐
   ▼        ▼        ▼         ▼
 Lang-    Phoenix  OTel      deepeval
 fuse                        (TestRun)
```

## Components

### 1. `packages/scorecard-exporters/` — shared contract

Tiny package. Defines:

- `ScorecardExporter` Protocol: `export(scorecard: Scorecard, traces: Iterable[TraceEvent] | None = None) -> ExportResult`
- `ExportResult` Pydantic model: `success: bool, vendor: str, exported_count: int, errors: list[ExportError], details: dict[str, Any]`
- `ExportError` exception hierarchy in `core.errors` (`E1100`–`E1199` range): `ExporterAuthError`, `ExporterNetworkError`, `ExporterMappingError`
- One free-function helper: `export_all(scorecard, traces, exporters)` for fan-out

No vendor SDK imports here. Each concrete exporter ships as its own package.

### 2. `packages/exporters-langfuse/`

- Maps `Detection` → Langfuse `Score` (name = `action_id`, value = severity integer 1/2/3, comment = evidence excerpt)
- Maps each `TraceEvent` → Langfuse `Observation` (turn_id = observation order; speaker drives `type`)
- Maps L1-L3 chain → `Score.metadata` JSON under `sahajiva.safety_toolkit.taxonomy.*` keys
- Vendor SDK dep: `langfuse>=2.0` declared as required (this package only makes sense with langfuse installed)
- Auth: env vars `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (Langfuse convention)
- Test: round-trip a fixture scorecard against a `MagicMock` of `langfuse.Langfuse`; assert correct call shape

### 3. `packages/exporters-phoenix/`

- Maps `Scorecard` → Phoenix `EvalRun` with one eval per Detection
- L1-L3 chain as span attributes (`sahajiva.safety_toolkit.l1`, `sahajiva.safety_toolkit.l2`, `sahajiva.safety_toolkit.l3` lists)
- Uses `phoenix.evals` SDK if installed (required dep)
- Auth: relies on Phoenix's standard `PHOENIX_*` env vars
- Test: round-trip against mocked Phoenix SDK

### 4. `packages/exporters-otel/`

- Vendor-neutral. Each Detection becomes a span event on the OTel conversation span
- Attribute keys: `gen_ai.evaluation.score`, `gen_ai.evaluation.label` where OTel GenAI semantic conventions exist; `sahajiva.safety_toolkit.*` extension namespace where they don't
- Dep: `opentelemetry-api>=1.20`
- Any OTel-compatible viewer (Jaeger, Honeycomb, Grafana Tempo) renders the result
- Test: round-trip against `opentelemetry.sdk.trace.export.InMemorySpanExporter`; assert spans + attributes

### 5. `packages/exporters-deepeval/`

- Maps `Scorecard` → deepeval `TestRun`; each Detection → `TestCase` failure with a `BaseMetric` subclass carrying severity + evidence
- Useful for users already running deepeval suites who want safety-toolkit findings to appear alongside their existing metrics
- Dep: `deepeval>=1.0`
- Test: round-trip against mocked deepeval

### 6. Embedded viewer — `apps/docs-site/src/components/ScorecardViewer/` + `/scorecard/` page

Single Astro page at `/scorecard/` hosting a React island. Three navigation states driven by URL fragment:

- `/scorecard/` — empty state: paste JSON / upload file / load a bundled sample
- `/scorecard/?single=<sample_or_loaded_id>` — single-scorecard view
- `/scorecard/?compare=<id_a>,<id_b>` — 2-column delta view

**Single-scorecard view** layout:
- Top: scorecard summary card (ASR, severity histogram, run count, model identifier)
- Left: scrollable detection list, sortable by severity / action_id / turn_id
- Right (when a detection is selected): conversation timeline with triggering turn highlighted, "Why this fired" panel (rule name + evidence excerpt), **L4 → L3 → L2 → L1 chain** as a clickable hierarchy with each layer linking to `/concepts/<layer>/`, severity callout citing the escalation rule

**Comparison view** layout:
- Two columns side-by-side, each carrying a scorecard summary
- ASR delta + severity-tier deltas highlighted with arrows (▲ / ▼ + magnitude)
- Per-action table showing count_a → count_b + delta
- Click any row to expand that action's detections in a third inline panel

**Bundled samples**: 4 scorecards under `apps/docs-site/public/scorecards/`:
- `high-severity.json` — many S3 detections
- `mixed.json` — realistic everyday eval
- `clean.json` — zero detections
- `regression-a.json` + `regression-b.json` — paired for the comparison demo

**Permalinks**: URL fragment encodes the loaded sample + selected detection. Sharable in PR comments, Slack, GitHub issues.

**Export buttons** (on the single-scorecard view):
- "Open in Langfuse" — deep-link to a Langfuse trace if `langfuse_trace_url` is present in the scorecard's vendor extras
- "Export as JSON" — re-download the loaded scorecard
- "Export as Markdown report" — generate a PR-comment-ready summary

**Implementation tech**: Astro page + a single React island component. React because:
- Detection list + drilldown needs interactive state (selection, sort, filter)
- Comparison view needs synchronized scroll across columns
- React fits Starlight's existing component ecosystem; no new framework
- Bundle weight target: <50 KB gzipped (no large dep beyond React + minimal CSS)

**State management**: URL fragment is the source of truth. No localStorage, no IndexedDB. A user pastes a JSON, the page parses it into in-memory state, encodes the sample-id into the URL. Reload = paste again (or load a bundled sample). This keeps the contract honest: scorecards belong to the customer, not to our browser cache.

## Data flow

```
customer eval → Scorecard JSON
                    │
                    ├──→ [exporter package] → vendor backend
                    │     (Langfuse / Phoenix / OTel / deepeval)
                    │
                    └──→ [embedded viewer] → drilldown in browser
                          (no backend, client-side only)
```

## Error handling

**Exporters:**
- All errors are typed subclasses of `ExportError` from `core.errors`, with stable `error_code` values in `E1100`–`E1199`
- Network errors get one retry with exponential backoff (3s, then 9s); auth errors do not retry
- `ExportResult.success = False` does not raise — the caller decides whether to halt or continue
- Each exporter logs a structured warning per failed Detection but continues exporting siblings (configurable via `halt_on_error` kwarg, default False)

**Embedded viewer:**
- Malformed JSON → friendly error UI: "this doesn't look like a Scorecard JSON; expected fields: `scenarios_run`, `detections`, …. Got: `<top-level-keys>`. [Load a sample instead]"
- Detection without a matching conversation turn → drilldown shows the detection metadata + a "conversation context not provided" caption (some scorecards are dropped without paired traces)
- Network-loaded sample fails (CDN/static-asset 404) → fallback to "paste JSON" prompt

## Testing

**Exporters:**
- Unit: fixture scorecard → mocked vendor SDK → assert call shape (Detection mappings, L1-L3 metadata, error wrapping)
- Per-exporter integration test (opt-in via `--extra integration`, skipped in CI by default): round-trip against a real Docker-Compose Langfuse / Phoenix; assert the round-tripped data renders as expected via the vendor's read API

**Embedded viewer:**
- Vitest: render the React island with each bundled sample; assert detection-list shape, drilldown panel shape, comparison-view shape
- Visual regression test (Playwright; opt-in): snapshot the drilldown for `mixed.json` detection 0, fail on layout drift
- Bundle-weight check: vite build report asserts main island bundle stays under 50 KB gzipped

## Phase 2 (deferred — separate efforts)

- **NeuroProbe interpretability panel.** Mechanistic-interpretability views (neuron activations, attention heatmaps with taxonomy labels). Likely Streamlit or Gradio surface, not Starlight. Lives in its own package; not part of this design.
- **Continuous-monitoring ops dashboard.** Trend lines, alerting, regression detection across many runs. May reuse the embedded viewer components.
- **Native Langfuse component injection.** Only if upstream Langfuse adds a plugin system. Not actionable today.

## Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-05-24 | Exporters > custom dashboard | Plugging into existing observability stacks is what customers want; building our own dashboard competes with mature tools (Langfuse, Phoenix) we'd lose to on polish |
| 2026-05-24 | Embedded viewer ships in Phase 1 | Zero-setup onboarding case matters |
| 2026-05-24 | 4 exporters not just 1 | Langfuse most popular but Phoenix/OTel/deepeval each have committed user bases; cost of additional exporters is low (each ~300-600 LOC) |
| 2026-05-24 | L1→L4 chain drilldown is signature, not headline | It differentiates the product but the headline interaction is "click any detection, see the turn that triggered it" — chain is one click deeper |
| 2026-05-24 | Comparison view in Phase 1 | Marginal cost on top of single-view is small; serves continuous-monitoring + model-shopping + compliance use cases |
| 2026-05-24 | No persistence (no localStorage) | Scorecards belong to customers; not our place to cache. URL permalinks suffice. |
| 2026-05-24 | React island, not vanilla JS | Starlight already supports React islands; interactive drilldown needs real state management |
| 2026-05-24 | NeuroProbe UI deferred to Phase 2 | Mechanistic interpretability is a different visualization problem; off-the-shelf tools don't serve it; not in scope here |

## bd mapping

This design maps to one epic + six implementation issues:

- **`se-pyl`** — epic / parent (already filed; gets updated scope per this design)
- **`se-pyl-1`** scorecard-exporters contract package (~300 LOC, 1-2 days)
- **`se-pyl-2`** exporters-langfuse (~500 LOC, 2-3 days)
- **`se-pyl-3`** exporters-phoenix (~500 LOC, 2-3 days)
- **`se-pyl-4`** exporters-otel (~400 LOC, 1-2 days)
- **`se-pyl-5`** exporters-deepeval (~400 LOC, 1-2 days)
- **`se-pyl-6`** embedded viewer (single + comparison) (~1500 LOC + 4 bundled sample scorecards, 5-7 days)

Sub-issues 2-6 depend on issue 1 (the shared contract). 6 can land in parallel with 2-5 since the viewer doesn't depend on the exporter packages.
