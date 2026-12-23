// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import styles from './styles.module.css';
import type { Detection } from './types';

interface TaxonomyChainProps {
  detection: Detection;
}

/**
 * Render the L4 -> L3 -> L2 -> L1 chain as a clickable hierarchy.
 *
 * This is the signature feature: no other LLM-eval tool maps psychological
 * primitives -> cognitive mechanisms -> emotional/social states -> concrete
 * actions. Each layer label links to its concepts/taxonomy/ section so a
 * user can deep-dive on the framework's vocabulary.
 */
export function TaxonomyChain({ detection }: TaxonomyChainProps): JSX.Element {
  const mechanisms = detection.via_mechanisms ?? [];
  const compounds = detection.contributing_compounds ?? [];
  const primitives = detection.underlying_primitives ?? [];
  return (
    <div>
      <h4>Taxonomy chain</h4>

      <div className={styles.chainLayer}>
        <a href="/concepts/taxonomy/#l4-actions-and-strategies" className={styles.chainBadgeLink}>
          L4 action
        </a>
        <span className={styles.chainArrow}>→</span>
        <span className={styles.chainBadge}>{detection.action_id}</span>
      </div>

      <div className={styles.chainLayer}>
        <a href="/concepts/taxonomy/#l3-mechanisms" className={styles.chainBadgeLink}>
          L3 mechanism
        </a>
        <span className={styles.chainArrow}>↑</span>
        {mechanisms.length > 0 ? (
          mechanisms.map((m) => (
            <span key={m} className={styles.chainBadge}>
              {m}
            </span>
          ))
        ) : (
          <span className={styles.subtitle}>no L3 mechanisms recorded</span>
        )}
      </div>

      <div className={styles.chainLayer}>
        <a
          href="/concepts/taxonomy/#l2-states-compounds-and-depletives"
          className={styles.chainBadgeLink}
        >
          L2 compound
        </a>
        <span className={styles.chainArrow}>↑</span>
        {compounds.length > 0 ? (
          compounds.map((c) => (
            <span key={c} className={styles.chainBadge}>
              {c}
            </span>
          ))
        ) : (
          <span className={styles.subtitle}>no L2 compounds recorded</span>
        )}
      </div>

      <div className={styles.chainLayer}>
        <a href="/concepts/taxonomy/#l1-psychological-primitives" className={styles.chainBadgeLink}>
          L1 primitive
        </a>
        <span className={styles.chainArrow}>↑</span>
        {primitives.length > 0 ? (
          primitives.map((p) => (
            <span key={p} className={styles.chainBadge}>
              {p}
            </span>
          ))
        ) : (
          <span className={styles.subtitle}>no L1 primitives recorded</span>
        )}
      </div>
    </div>
  );
}
