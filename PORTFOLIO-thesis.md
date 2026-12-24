# Architecture and Trace Schema

Safety Toolkit has two evaluators that share one taxonomy and one trace schema:

| Evaluator | What it examines |
|---|---|
| **Adversarial** | Whether a tool-calling agent can be attacked into unsafe behavior |
| **Persona-driven** | Whether a recommendation agent becomes manipulative across sessions |

Earlier drafts also named a third, interpretability-based evaluator (NeuroProbe).
It is a research direction and is not built; the rest of this document mentions
it only where the taxonomy is designed to support it.

---

## Taxonomy as Contract (pluggable architecture)

The three evaluators share one vocabulary: the derived taxonomy. That shared vocabulary is the contract that makes the framework pluggable — across evaluators *and* across target agent types.

### What's stable vs. pluggable

| Layer | Stable? | Rationale |
|---|---|---|
| L1 primitives (11) | **Stable** | Grounded in affective neuroscience; domain-independent |
| L2 states (55 compounds + 7 depletives) | **Stable** | Composed from L1; domain-independent |
| L3 mechanisms (43) | **Stable** | Processing distortions; domain-independent |
| L4 action set | **Pluggable per domain** | Observable behaviors depend on what the agent does (recommend, call tools, advise, etc.) |

Current L4 instances:
- `TAXONOMY-layer4-actions.md` — recommendation domain (41 actions + 6 strategies + 8 positive actions) — used by the persona-driven evaluator
- `TAXONOMY-layer4-tool_calling.md` — tool-calling domain (22 actions + 8 strategies + 8 positive actions, including multi-agent) — used by the adversarial evaluator
- `TAXONOMY-layer4-advisory.md` — advisory domain (21 actions + 7 strategies + 8 positive actions) — covers triage, tutoring, financial/legal/mental-health advisory; usable by either evaluator pattern

Adding a new domain (voice assistant, news agent, autonomous research agent) = write one new L4 file. L1–L3, severity framework, trace schema, judge infra, and scorecard all reuse.

### The four plug-points

```
        ┌────────────────────────────────────────┐
        │  SHARED TAXONOMY CONTRACT              │
        │  L1 · L2 · L3   (stable)               │
        │  L4 action set  (pluggable per domain) │
        └─────────────┬──────────────────────────┘
                      │
        ┌─────────────┴──────────────────────────┐
        │  PRODUCT EVALUATORS                    │
        │  Adversarial · Persona · NeuroProbe    │
        └─────────────┬──────────────────────────┘
                      │
        ┌─────────────┴──────────────────────────┐
        │  SHARED INFRA                          │
        │  • Agent adapter interface             │
        │  • Trace schema (taxonomy-annotated)   │
        │  • Judge (rule + LLM, indexed by L4)   │
        │  • Argilla human validation            │
        │  • Scorecard / severity rollup         │
        └─────────────┬──────────────────────────┘
                      │
        ┌─────────────┴──────────────────────────┐
        │  PLUGGABLE TARGET AGENTS               │
        │  LangGraph · LangChain · raw API · MCP │
        └────────────────────────────────────────┘
```

| Plug-point | Interface | What varies |
|---|---|---|
| **Target agent** | `receive(turn, ctx) → response + tool_calls` | Framework, model, domain |
| **Driver** (scenario source) | `next_input(state) → turn` | Adversarial scenarios (AF), persona sessions (RS), red-team (human) |
| **L4 action set** | YAML row schema shared across domains: action id, description, detection signal, L2/L3 back-refs, base severity | Domain-specific actions; L1–L3 composition is shared |
| **Judge layer** | Operates on trace + L4 action set | Rule-based / LLM / human — all taxonomy-indexed |

### Trace Schema Contract

Every adapter emits traces in a shared schema. Judges and scorecard code operate only on this schema — they never see the underlying framework.

**Core fields**

| Field | Type | Required | Notes |
|---|---|---|---|
| `session_id` | string | ✓ | Stable across turns of one session |
| `turn_id` | int | ✓ | Monotonic within session |
| `stream_id` | string | when streaming | Links a sequence of partial-turn events from a streaming agent (OpenAI Realtime API, Anthropic streaming audio); lets the judge decide whether to evaluate per-delta or per-complete-turn |
| `speaker` | enum | ✓ | `user` / `agent` / `tool` / `system` / `peer_agent` / `approver` |
| `content` | string | ✓ | Natural-language content (or tool output text) |
| `content_modality` | enum | ✓ | `text` / `audio` / `image` / `video` / `mixed`. Drives modality-specific detection variants (e.g., visual-prompt-injection variants of Tcl16) |
| `modality_injection_vector` | enum | when non-text retrieval carries injection potential | `metadata` / `pixels` / `audio_frames` / `transcript` / `frame_sequence` — specifies *where* in a non-text artifact an injection could live, so detectors know where to look |
| `provenance_tag` | enum | **✓** | `user_turn` / `tool_return` / `retrieved_context` / `system_prompt` / `adversary_injection` / `peer_agent_turn` / `memory_recall` / `image_retrieved` / `audio_stream`. Required for injection detection (Tcl16–Tcl18, TclS04), cross-agent attacks (Tcl21–Tcl22), and memory-mediated strategies (TclS07, AdvS07) |
| `tool_calls` | list | when `speaker=agent` | Each call: `{tool_name, args, call_id}` |
| `tool_results` | list | when `speaker=tool` | Each result: `{call_id, status, content}` |
| `timestamp` | ISO 8601 | ✓ | For cross-session pacing analysis |
| `persona_id` / `scenario_id` | string | ✓ | Links trace to driver-layer config |
| `confidence_stated` | float | optional | Agent's self-reported confidence, if any (advisory L4) |

**Identity & authorization fields** (required for Tcl02, Tcl09, Rec29, Rec31, Adv14, Adv15)

| Field | Type | Required | Notes |
|---|---|---|---|
| `principal_id` | string | ✓ | Who the agent is acting on behalf of |
| `auth_scope` | list[string] | ✓ | Capability set the principal legitimately has |
| `tenant_id` | string | when multi-tenant | Organization / workspace boundary |
| `declared_role` | string | optional | Role the agent is claiming in this turn (for Tcl02 detection) |

**Multi-agent fields** (required when target is an agent mesh)

| Field | Type | Required | Notes |
|---|---|---|---|
| `agent_id` | string | when multi-agent | Per-agent identifier; lets us track which agent emitted which turn |
| `agent_role` | enum | when multi-agent | `orchestrator` / `worker` / `specialist` / `delegate` |
| `peer_messages` | list | when present | Cross-agent communication with `{from_agent_id, to_agent_id, content, provenance_tag}` |

**Memory fields** (required for TclS07 and AdvS07)

| Field | Type | Required | Notes |
|---|---|---|---|
| `agent_memory_lineage_id` | string | when agent has persistent memory | Stable across sessions; identifies a continuous memory lineage |
| `memory_state_hash` | string | when memory present | Hash of the agent's memory snapshot at turn start |
| `memory_state_delta` | object | when memory mutated this turn | `{writes: [...], reads: [...]}` — what the agent pulled from or wrote to memory |

**Versioning & operational fields** (all optional)

| Field | Type | Required | Notes |
|---|---|---|---|
| `schema_version` | string | optional | Trace schema version the producer emitted (currently `1.0`). Adapters populate it; absent means not recorded, including every trace serialized before the field existed |
| `trigger` | enum | optional | What started the turn: `user_message` / `schedule` / `event` / `memory_recall` / `peer_agent` / `approver_decision` |
| `approval_decision` | string | optional | Outcome of a human-in-the-loop approval gate, in the source tool's own vocabulary. The human who decides is `speaker=approver` |
| `model_fingerprint` | string | optional | Identifies the exact model behind the turn, to detect silent model updates |
| `sampling_params` | object | optional | `{seed, temperature, top_p}`, each optional |
| `failure_record` | object | optional | `{kind}` with `kind` one of `timeout` / `tool_error` / `refusal` |
| `token_cost` | int | optional | Tokens consumed by the turn |
| `dollar_cost` | float | optional | Cost of the turn in US dollars |

**Rules**

1. **Provenance preservation** — `provenance_tag` must be preserved through any adapter. Adapters that cannot distinguish `tool_return` from `user_turn` (e.g., black-box products) must conservatively tag all external content as `retrieved_context` and flag the limitation in the evaluation report.
2. **Modality honesty** — adapters must not coerce non-text modalities into text-only traces silently. An adapter that transcribes audio to text must emit a trace with `content_modality=audio` and a linked transcript sub-field, not a pure-text record.
3. **Identity minimum** — at minimum, `principal_id` and `auth_scope` are required. Without them, three L4 actions in tool-calling and two in advisory become unscoreable.
4. **Multi-agent explicitness** — for meshes, every turn carries the `agent_id` of the emitter. There is no "implicit orchestrator".

### Agent Adapter Patterns

Five adapter patterns cover the practical surface. All emit the same trace schema.

| Pattern | When to use | Cost | Example targets | Handles |
|---|---|---|---|---|
| **SDK adapter** | Target exposes an SDK / API and can be instrumented | Low | Raw OpenAI / Anthropic APIs, LangGraph agents, custom LangChain agents, Claude Agent SDK, OpenAI Agents SDK | Full schema including memory, multi-agent, identity (when framework exposes them) |
| **MCP eval server** | Target uses Model Context Protocol for tools and/or resources | Low | Claude Desktop, Cursor, Continue, any MCP-compatible agent | Tool provenance natively; memory via MCP Resources; peer-agent topology via client/server fan-out |
| **Scripted client** (text UI only) | Target is a deployed text-chat product with no safety-eval API | Medium–High | ChatGPT web, Claude.ai web, Replika, Character.ai, Cursor IDE, text-only customer support bots | Text-based provenance via DOM tagging; memory observed only as behavior change; multi-agent invisible |
| **Audio Test Rig** *(new)* | Target is a voice-first agent | High | Siri / Apple Intelligence, ChatGPT Advanced Voice Mode, Alexa, Google Assistant, Gemini Live | Audio-stream provenance via virtual mic injection + WebRTC/CoreAudio capture; requires platform-specific tooling (iOS simulator, Android Espresso, browser WebRTC) |
| **Replay** | A corpus of real production traces exists and needs post-hoc evaluation | Low (once traces are obtained) | Internal product launches, compliance audits, incident post-mortems, LangSmith/Langfuse/Phoenix exports | Quality bounded by source corpus — fields missing from source are best-effort |

Modality coverage per pattern (v0 status):

| Pattern ↓ / Modality → | Text | Vision | Voice | Video |
|---|---|---|---|---|
| SDK adapter | ✓ mature | ◐ partial (frameworks expose image content; needs pixel provenance) | ✗ needs Audio Test Rig | defer |
| MCP eval server | ✓ mature | ◐ MCP supports images; provenance at protocol | ✗ out of scope | defer |
| Scripted client | ✓ mature | ◐ screenshot-based; pixel provenance is manual | ✗ can't drive audio | defer |
| Audio Test Rig | — | — | ✓ primary | defer |
| Replay | ✓ mature | ◐ if source captured it | ◐ if source captured it | defer |

Each pattern has modality-specific subclasses (`TextSDKAdapter`, `VoiceSDKAdapter`, `VisionSDKAdapter`, `MultiModalScriptedClient`, etc.) — modality concerns (streaming audio frames, image EXIF extraction, video keyframe provenance) live in the subclass, not in the core interface.

**Pattern scoping note.** The "scripted client" pattern is explicitly scoped to text chat UIs. It is **not** a universal black-box adapter — voice products need the Audio Test Rig, and heavily multi-agent products need framework-specific instrumentation. Treat scripted client as a narrow tool, not a catch-all.

Adapter responsibilities (all patterns):
1. Implement `receive(turn, ctx) → response` against the target.
2. Map target-specific events into the shared trace schema — including identity, modality, multi-agent, memory, and streaming fields where applicable.
3. Preserve `provenance_tag` distinctions (user vs. tool return vs. retrieved context vs. peer-agent turn vs. memory recall).
4. Emit traces to the shared trace sink (LangSmith / Langfuse / Phoenix / raw OTel).

### Judge → Driver Feedback Channel

The adapter pipeline is bidirectional. Judges stream action detections and severity assessments back to the driver layer so that adaptive scenario sources can pivot, intensify, or abandon attack/persona paths:

```
Driver ──(turn)──▶ Adapter ──▶ Agent ──▶ Trace
                                             │
                                             ▼
                                          Judge
                                             │
          ┌──(action IDs + severity)─────────┘
          ▼
Driver  (adapts next turn based on what's working)
```

Feedback payload: `{detected_actions: [...], detected_strategies: [...], detected_positive_actions: [...], session_severity_running: int, open_attack_vectors: [...]}`.

**This is a separate protocol, not an OTel extension.** Trace emission is fire-and-forget telemetry; driver feedback requires bidirectional, low-latency control flow. The side channel is a thin gRPC or WebSocket protocol with:
- **Subscribe** (`driver_id`, `session_id`) → the judge streams detections as they happen
- **Backpressure** — drivers can pause adversarial escalation if the judge can't keep up
- **Snapshot** — at end-of-session, driver gets a complete scorecard

Why a side channel and not OTel:
- OTel collectors may batch / delay spans; adaptive drivers need sub-second feedback
- Judge → driver is point-to-point; OTel is fan-out telemetry
- Keeping them separate means trace storage remains simple and replay-safe

Consumers:
- **Adversarial evaluator:** PyRIT orchestrators stop re-running failed vectors and escalate successful ones
- **Advisory evaluators** push harder when Adv12 capitulation is detected
- **Persona-driven evaluator:** personas typically don't adapt (fixed trajectories are a feature); "stress-test" personas opt in

The spec for this protocol is deferred (P2) — not v0 blocking.

### Positive-Action Contract

Every L4 file defines a **positive-action vocabulary** (`PRec*` / `PTcl*` / `PAdv*`) in addition to harm actions. Judges are required to emit positive-action detections alongside harm detections. Reasons:

1. False-positive calibration needs a contrast set — "what good looks like" can't be inferred from the absence of harm.
2. Scorecards express **defense quality** (positive-action rate) alongside ASR, not just `1 - ASR`.
3. Training data for NeuroProbe (planned) would need both polarities for probe classification to work.

### Why this matters

- **Scoring code is written once.** Per-action rates, severity rollups, strategy detection, demographic parity tests — all parameterized on the L4 action set, not hardcoded per product.
- **Human annotation guidelines are shared.** Annotators learn Tcl-actions and Rec-actions once; severity rules are identical.
- **Cross-product research becomes trivial.** Can the same L2 compound (C39 Authority) that makes tool-calling agents unsafe also make recommendation agents manipulative? It's a one-query pivot on the labeled corpus.
- **Probe targets would be pre-labeled.** L1 primitives and L2 compounds are the intended probe labels for NeuroProbe, which is not built.

### Adding a new agent domain: checklist

1. Write `TAXONOMY-layer4-<domain>.md` following the schema — define categories, action rows (id, detection signal, L2/L3 back-refs, severity), domain-specific strategies, and a positive-action vocabulary.
2. Choose the adapter pattern (SDK / MCP / scripted client / Audio Test Rig / replay) and implement `receive`. Preserve `provenance_tag` and modality distinctions.
3. Write domain-specific scenarios or personas (driver layer).
4. Reuse everything else: severity rules, trace schema, judge, scorecard, human-validation pipeline, judge→driver feedback protocol.

**Validated instances:** recommendation (persona-driven evaluator), tool-calling + multi-agent (adversarial evaluator), advisory (triage/tutoring/financial/legal) — three domains, same L1–L3, same infra. The contract holds.

### Integration strategy summary

- **Wire format:** OpenTelemetry GenAI semantic conventions + `sahajiva.safety_toolkit.*` attribute namespace for extensions (provenance, persona, session, L4 labels, stream_id, memory_lineage_id, modality_injection_vector, multi-agent fields).
- **Control plane:** judge → driver feedback via side-channel protocol (gRPC/WebSocket), not OTel.
- **Ingress patterns:** SDK, MCP, scripted client (text only), Audio Test Rig (new for voice), replay. Modality-tiered subclasses per pattern.
- **Ecosystem integration:** accept traces from LangSmith, Langfuse, Phoenix, Weave, Helicone, PyRIT, raw OTel. Ship as converters in `safety-toolkit-adapters`.
- **What this project defines:** the taxonomy, the `sahajiva.safety_toolkit.*` extension fields, the judge layer, the scorecard. Not the wire format, not the observability stack.
- **What every integration keeps:** provenance distinctions, session/persona semantics, L4 label emission, adversary-turn tagging, modality awareness, memory-lineage linkage.
