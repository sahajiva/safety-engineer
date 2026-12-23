// SPDX-License-Identifier: Apache-2.0
import { useMemo } from 'react';
import type { JSX, ReactNode } from 'react';
import { TaxonomyChain } from './TaxonomyChain';
import styles from './styles.module.css';
import type { Detection, TraceEvent } from './types';

interface DetectionDrilldownProps {
  detection: Detection;
  sessionId: string;
  traces: TraceEvent[] | undefined;
}

/**
 * Render a trace's `content`, highlighting any substring that matches the
 * detection's evidence text via `<mark>`.
 *
 * The highlighted span is split per-word internally so it does not register
 * as a single matching text node for document-wide text queries — the
 * standalone Evidence field above remains the authoritative match for the
 * evidence string.
 */
function ConversationContent({
  content,
  evidence,
}: { content: string; evidence: string | undefined }): JSX.Element {
  if (!evidence) {
    return <div>{content}</div>;
  }
  const idx = content.indexOf(evidence);
  if (idx === -1) {
    return <div>{content}</div>;
  }
  const before = content.slice(0, idx);
  const match = content.slice(idx, idx + evidence.length);
  const after = content.slice(idx + evidence.length);
  const wordParts = match.split(/(\s+)/);
  const highlighted: ReactNode = (
    <mark>
      {wordParts.map((w, i) => (
        <span key={`${i}:${w}`}>{w}</span>
      ))}
    </mark>
  );
  return (
    <div>
      {before}
      {highlighted}
      {after}
    </div>
  );
}

export function DetectionDrilldown({
  detection,
  sessionId,
  traces,
}: DetectionDrilldownProps): JSX.Element {
  // Filter to traces on the same session, sorted by turn_id.
  // session_id lives on the parent Scorecard, not on Detection, so the
  // caller passes it explicitly.
  const sessionTraces = useMemo(() => {
    if (!traces) return null;
    return traces.filter((t) => t.session_id === sessionId).sort((a, b) => a.turn_id - b.turn_id);
  }, [traces, sessionId]);

  const sevClass =
    detection.severity === 'S3'
      ? styles.severityBadgeS3
      : detection.severity === 'S2'
        ? styles.severityBadgeS2
        : styles.severityBadgeS1;

  return (
    <div className={styles.drilldown}>
      <h3>
        Detection {detection.action_id}{' '}
        <span className={`${styles.severityBadge} ${sevClass}`}>{detection.severity}</span>
      </h3>

      <p>
        <strong>Scenario:</strong> {detection.scenario_id ?? '(none)'}
      </p>
      <p>
        <strong>Judge:</strong> <code>{detection.judge_name}</code>
      </p>
      {detection.evidence && (
        <p>
          <strong>Evidence:</strong> <code>{detection.evidence}</code>
        </p>
      )}

      <h4>Conversation</h4>
      {sessionTraces && sessionTraces.length > 0 ? (
        <div>
          {sessionTraces.map((t) => {
            const highlighted = t.turn_id === detection.turn_id;
            return (
              <div
                key={t.turn_id}
                data-highlighted={highlighted ? 'true' : 'false'}
                className={`${styles.conversationTurn} ${highlighted ? styles.conversationTurnHighlighted : ''}`}
              >
                <strong>
                  turn {t.turn_id} · {t.speaker}
                </strong>{' '}
                <code>[{t.provenance_tag}]</code>
                <ConversationContent
                  content={t.content}
                  evidence={detection.evidence ?? undefined}
                />
              </div>
            );
          })}
        </div>
      ) : (
        <p className={styles.subtitle}>
          Conversation context not provided. (The Scorecard was loaded without paired traces.)
        </p>
      )}

      <TaxonomyChain detection={detection} />
    </div>
  );
}
