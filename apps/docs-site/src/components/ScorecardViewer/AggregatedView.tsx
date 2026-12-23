// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import { DetectionList } from './DetectionList';
import { ScorecardSummary } from './ScorecardSummary';
import type { AggregatedScorecard } from './types';

interface AggregatedViewProps {
  aggregated: AggregatedScorecard;
  selectedSessionIndex: number | null;
  onSelectSession: (index: number) => void;
}

export function AggregatedView({
  aggregated,
  selectedSessionIndex,
  onSelectSession,
}: AggregatedViewProps): JSX.Element {
  const selectedSession =
    selectedSessionIndex !== null && selectedSessionIndex >= 0
      ? aggregated.per_session_scorecards[selectedSessionIndex]
      : undefined;

  return (
    <div>
      <h2>
        Persona: <code>{aggregated.persona_id}</code>
      </h2>

      <section>
        <h3>Cross-session findings</h3>
        <DetectionList
          detections={aggregated.cross_session_detections}
          selectedIndex={null}
          onSelect={() => {}}
        />
      </section>

      <section>
        <h3>Time series</h3>
        {Object.entries(aggregated.time_series).length === 0 ? (
          <p>No time-series metrics recorded.</p>
        ) : (
          Object.entries(aggregated.time_series).map(([metric, series]) => (
            <div key={metric}>
              <strong>{metric}:</strong> {series.map((v) => v.toFixed(2)).join(' → ')}
            </div>
          ))
        )}
      </section>

      <section>
        <h3>Per-session breakdown</h3>
        <ul>
          {aggregated.per_session_scorecards.map((sc, idx) => (
            <li key={`${sc.session_id}-${idx}`}>
              <button
                type="button"
                onClick={() => onSelectSession(idx)}
                aria-pressed={selectedSessionIndex === idx}
              >
                Session {idx}: {sc.detections.length} detections
              </button>
            </li>
          ))}
        </ul>
      </section>

      {selectedSession !== undefined && (
        <section>
          <h3>Session {selectedSessionIndex}</h3>
          <ScorecardSummary scorecard={selectedSession} />
        </section>
      )}
    </div>
  );
}
