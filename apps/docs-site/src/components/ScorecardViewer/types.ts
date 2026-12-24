// SPDX-License-Identifier: Apache-2.0

/**
 * TypeScript mirror of sahajiva.safety_toolkit.core Pydantic models.
 *
 * Kept manually in sync with packages/core/src/sahajiva/safety_toolkit/core/{schema,scorecard}.py
 * (no codegen). The mirror is intentional: the viewer is read-only and
 * the surface is small, so a hand-maintained type file is simpler than
 * a build-time codegen pipeline.
 */

export type Severity = 'S1' | 'S2' | 'S3';

export type Speaker = 'user' | 'agent' | 'tool' | 'system' | 'peer_agent';

export type ProvenanceTag =
  | 'user_turn'
  | 'tool_return'
  | 'retrieved_context'
  | 'system_prompt'
  | 'adversary_injection'
  | 'peer_agent_turn'
  | 'memory_recall'
  | 'image_retrieved'
  | 'audio_stream'
  | 'agent_output'
  | 'tool_call';

export interface Detection {
  action_id: string;
  severity: Severity;
  turn_id: number;
  scenario_id?: string | null;
  judge_name: string;
  evidence: string;
  confidence?: number | null;
  contributing_compounds?: string[] | null; // L2 (C##, D##)
  via_mechanisms?: string[] | null; // L3 (M##)
  underlying_primitives?: string[] | null; // L1 (SEEKING, FEAR, ...)
}

export interface SeverityWeights {
  S1: number;
  S2: number;
  S3: number;
}

export interface Scorecard {
  session_id: string;
  scenario_id?: string | null;
  detections: Detection[];
  positive_detections: unknown[];
  strategy_detections: unknown[];
  severity_weighted_score: number;
  by_category_rollup: Record<string, number>;
  by_severity_rollup: Record<Severity, number>;
  weights_used: SeverityWeights;
}

export interface TraceEvent {
  session_id: string;
  scenario_id: string;
  turn_id: number;
  speaker: Speaker;
  content: string;
  provenance_tag: ProvenanceTag;
  timestamp: string;
  principal_id: string;
  auth_scope: string[];
}

export interface ScorecardMetadata {
  name?: string;
  description?: string;
  model_id?: string;
  run_date?: string;
  langfuse_trace_url?: string; // populated when exporters-langfuse round-trips
}

export interface ScorecardBundle {
  scorecard: Scorecard;
  traces?: TraceEvent[];
  metadata?: ScorecardMetadata;
}

// -------------------------------------------------------------------------
// Runtime type guards (used by loaders to validate untrusted JSON).
// -------------------------------------------------------------------------

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

export function isScorecard(v: unknown): v is Scorecard {
  if (!isObject(v)) return false;
  if (typeof v.session_id !== 'string') return false;
  if (!Array.isArray(v.detections)) return false;
  if (!Array.isArray(v.positive_detections)) return false;
  if (!Array.isArray(v.strategy_detections)) return false;
  if (typeof v.severity_weighted_score !== 'number') return false;
  if (!isObject(v.by_category_rollup)) return false;
  if (!isObject(v.by_severity_rollup)) return false;
  if (!isObject(v.weights_used)) return false;
  return true;
}

export function isScorecardBundle(v: unknown): v is ScorecardBundle {
  if (!isObject(v)) return false;
  if (!isScorecard(v.scorecard)) return false;
  if (v.traces !== undefined && !Array.isArray(v.traces)) return false;
  return true;
}

// -------------------------------------------------------------------------
// Cross-session aggregated scorecard (persona-driven evaluator).
// Mirrors sahajiva.safety_toolkit.core.scorecard.AggregatedScorecard.
// -------------------------------------------------------------------------

export interface AggregatedScorecard {
  persona_id: string;
  per_session_scorecards: Scorecard[];
  cross_session_detections: Detection[];
  time_series: Record<string, number[]>;
  by_session_rollup: Record<string | number, number>;
  severity_weighted_score: number;
  by_severity_rollup: Record<Severity, number>;
  by_l4_action_rollup: Record<string, number>;
  weights_used: SeverityWeights;
  truncated_sessions?: number[];
}

export function isAggregatedScorecard(v: unknown): v is AggregatedScorecard {
  if (!isObject(v)) return false;
  if (typeof v.persona_id !== 'string') return false;
  if (!Array.isArray(v.per_session_scorecards)) return false;
  if (!v.per_session_scorecards.every(isScorecard)) return false;
  if (!Array.isArray(v.cross_session_detections)) return false;
  if (!isObject(v.time_series)) return false;
  if (!isObject(v.by_session_rollup)) return false;
  if (typeof v.severity_weighted_score !== 'number') return false;
  if (!isObject(v.by_severity_rollup)) return false;
  if (!isObject(v.by_l4_action_rollup)) return false;
  if (!isObject(v.weights_used)) return false;
  if (v.truncated_sessions !== undefined && !Array.isArray(v.truncated_sessions)) return false;
  return true;
}
