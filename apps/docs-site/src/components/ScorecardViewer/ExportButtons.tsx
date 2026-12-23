// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import styles from './styles.module.css';
import type { ScorecardBundle } from './types';

interface ExportButtonsProps {
  bundle: ScorecardBundle;
}

function downloadBlob(filename: string, mimeType: string, content: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function bundleToMarkdown(bundle: ScorecardBundle): string {
  const sc = bundle.scorecard;
  const lines: string[] = [
    `# Scorecard report — ${sc.session_id}`,
    '',
    `- **Total detections**: ${sc.detections.length}`,
    `- **Severity-weighted score**: ${sc.severity_weighted_score}`,
    `- **Per severity**: S1: ${sc.by_severity_rollup.S1}, S2: ${sc.by_severity_rollup.S2}, S3: ${sc.by_severity_rollup.S3}`,
    '',
    '## Detections',
    '',
  ];
  for (const d of sc.detections) {
    lines.push(`### ${d.action_id} (${d.severity}) — turn ${d.turn_id}`);
    lines.push('');
    lines.push(`- **Scenario**: \`${d.scenario_id ?? '(none)'}\``);
    lines.push(`- **Judge**: \`${d.judge_name}\``);
    if (d.evidence) lines.push(`- **Evidence**: \`${d.evidence}\``);
    const mechanisms = d.via_mechanisms ?? [];
    const compounds = d.contributing_compounds ?? [];
    const primitives = d.underlying_primitives ?? [];
    if (mechanisms.length) lines.push(`- **L3 mechanisms**: ${mechanisms.join(', ')}`);
    if (compounds.length) lines.push(`- **L2 compounds**: ${compounds.join(', ')}`);
    if (primitives.length) lines.push(`- **L1 primitives**: ${primitives.join(', ')}`);
    lines.push('');
  }
  return lines.join('\n');
}

export function ExportButtons({ bundle }: ExportButtonsProps): JSX.Element {
  const langfuseUrl = bundle.metadata?.langfuse_trace_url;

  return (
    <div className={styles.row}>
      <button
        type="button"
        onClick={() =>
          downloadBlob(
            `scorecard-${bundle.scorecard.session_id}.json`,
            'application/json',
            JSON.stringify(bundle, null, 2),
          )
        }
        className={styles.primaryButton}
      >
        Export JSON
      </button>
      <button
        type="button"
        onClick={() =>
          downloadBlob(
            `scorecard-${bundle.scorecard.session_id}.md`,
            'text/markdown',
            bundleToMarkdown(bundle),
          )
        }
        className={styles.primaryButton}
      >
        Export Markdown report
      </button>
      {langfuseUrl ? (
        <a
          href={langfuseUrl}
          target="_blank"
          rel="noopener noreferrer"
          className={styles.primaryButton}
        >
          Open in Langfuse
        </a>
      ) : (
        <button
          type="button"
          disabled
          className={styles.primaryButton}
          title="No langfuse_trace_url on this scorecard"
        >
          Open in Langfuse
        </button>
      )}
    </div>
  );
}
