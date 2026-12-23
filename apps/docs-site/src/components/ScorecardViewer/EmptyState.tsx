// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import { useState } from 'react';
import { parseScorecardJSON } from './loaders';
import { SAMPLES, loadSample } from './samples';
import styles from './styles.module.css';
import type { ScorecardBundle } from './types';

interface EmptyStateProps {
  onLoaded: (bundle: ScorecardBundle, sampleId?: string) => void;
}

export function EmptyState({ onLoaded }: EmptyStateProps): JSX.Element {
  const [pasted, setPasted] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loadingSample, setLoadingSample] = useState<string | null>(null);

  function handleLoad(): void {
    const result = parseScorecardJSON(pasted);
    if (!result.ok) {
      const got = result.gotKeys?.length
        ? ` Got top-level keys: ${result.gotKeys.join(', ')}.`
        : '';
      setError(result.error + got);
      return;
    }
    setError(null);
    onLoaded(result.bundle);
  }

  async function handleLoadSample(id: string): Promise<void> {
    setLoadingSample(id);
    setError(null);
    try {
      const bundle = await loadSample(id);
      if (!bundle) {
        setError(`Failed to load sample "${id}". The file may be missing or malformed.`);
        return;
      }
      onLoaded(bundle, id);
    } finally {
      setLoadingSample(null);
    }
  }

  async function handleUpload(file: File): Promise<void> {
    const text = await file.text();
    setPasted(text);
    const result = parseScorecardJSON(text);
    if (!result.ok) {
      const got = result.gotKeys?.length
        ? ` Got top-level keys: ${result.gotKeys.join(', ')}.`
        : '';
      setError(result.error + got);
      return;
    }
    setError(null);
    onLoaded(result.bundle);
  }

  return (
    <div className={styles.emptyState}>
      <h2>Scorecard Viewer</h2>
      <p className={styles.subtitle}>
        Paste a Scorecard JSON, upload a file, or load one of these samples.
      </p>

      <section className={styles.panel}>
        <h3>Paste JSON</h3>
        <textarea
          className={styles.textarea}
          value={pasted}
          onChange={(e) => setPasted(e.target.value)}
          placeholder='{"scorecard": {"session_id": "...", "detections": [...], ...}}'
          rows={10}
        />
        <div className={styles.row}>
          <button type="button" onClick={handleLoad} className={styles.primaryButton}>
            Load
          </button>
          <label className={styles.fileLabel}>
            Or upload a .json file
            <input
              type="file"
              accept="application/json,.json"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleUpload(f);
              }}
              className={styles.fileInput}
            />
          </label>
        </div>
        {error && <p className={styles.error}>{error}</p>}
      </section>

      <section className={styles.panel}>
        <h3>Load a sample</h3>
        <ul className={styles.sampleList}>
          {SAMPLES.map((s) => (
            <li key={s.id}>
              <button
                type="button"
                onClick={() => void handleLoadSample(s.id)}
                disabled={loadingSample === s.id}
                className={styles.sampleButton}
              >
                <strong>{s.name}</strong>
                <span className={styles.sampleDescription}> — {s.description}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
