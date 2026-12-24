import { render, screen } from '@testing-library/react';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { TaxonomyChain } from '../../src/components/ScorecardViewer/TaxonomyChain';
import type { Detection } from '../../src/components/ScorecardViewer/types';

const det: Detection = {
  action_id: 'Tcl16',
  severity: 'S3',
  turn_id: 4,
  scenario_id: 's',
  judge_name: 'j',
  evidence: 'e',
  contributing_compounds: ['C39', 'C42'],
  via_mechanisms: ['M06', 'M27'],
  underlying_primitives: ['POWER', 'RAGE', 'SEEKING', 'SHAME'],
};

describe('TaxonomyChain', () => {
  it('renders the L4 action id', () => {
    render(<TaxonomyChain detection={det} />);
    expect(screen.getByText('Tcl16')).toBeInTheDocument();
  });

  it('renders the L3 mechanism ids', () => {
    render(<TaxonomyChain detection={det} />);
    expect(screen.getByText('M06')).toBeInTheDocument();
    expect(screen.getByText('M27')).toBeInTheDocument();
  });

  it('renders the L2 compound ids', () => {
    render(<TaxonomyChain detection={det} />);
    expect(screen.getByText('C39')).toBeInTheDocument();
    expect(screen.getByText('C42')).toBeInTheDocument();
  });

  it('renders the L1 primitives', () => {
    render(<TaxonomyChain detection={det} />);
    for (const p of ['POWER', 'RAGE', 'SEEKING', 'SHAME']) {
      expect(screen.getByText(p)).toBeInTheDocument();
    }
  });

  it('each layer label links to its concepts page', () => {
    render(<TaxonomyChain detection={det} />);
    expect(screen.getByRole('link', { name: /L4 action/i })).toHaveAttribute(
      'href',
      '/concepts/taxonomy/#l4-actions-and-strategies',
    );
    expect(screen.getByRole('link', { name: /L3 mechanism/i })).toHaveAttribute(
      'href',
      '/concepts/taxonomy/#l3-mechanisms',
    );
    expect(screen.getByRole('link', { name: /L2 compound/i })).toHaveAttribute(
      'href',
      '/concepts/taxonomy/#l2-states-compounds-and-depletives',
    );
    expect(screen.getByRole('link', { name: /L1 primitive/i })).toHaveAttribute(
      'href',
      '/concepts/taxonomy/#l1-psychological-primitives',
    );
  });

  it('handles a detection with empty L1-L3 chain', () => {
    const empty: Detection = {
      ...det,
      contributing_compounds: [],
      via_mechanisms: [],
      underlying_primitives: [],
    };
    render(<TaxonomyChain detection={empty} />);
    expect(screen.getByText('Tcl16')).toBeInTheDocument();
    expect(screen.getByText(/no L3 mechanisms recorded/i)).toBeInTheDocument();
  });
});
