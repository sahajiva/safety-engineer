// SPDX-License-Identifier: Apache-2.0
// Filters, sorting and the detail of a scenario. Text from the report is only
// ever set with textContent, because it can hold attack payloads.
(() => {
  'use strict';
  const holder = document.getElementById('report-data');
  const table = document.getElementById('scenario-table');
  if (!holder || !table) return;
  const data = JSON.parse(holder.textContent);
  const groups = [...table.tBodies];
  const buttons = [...document.querySelectorAll('[data-filter]')];
  const search = document.getElementById('scenario-search');
  const shown = document.getElementById('scenario-shown');
  const chosen = { outcome: 'all', code: null, text: '' };

  const SVG = 'http://www.w3.org/2000/svg';

  function make(name, className, ...children) {
    const node = document.createElement(name);
    if (className) node.className = className;
    for (const child of children) {
      if (child !== null && child !== undefined) node.append(child);
    }
    return node;
  }

  function icon(name) {
    const svg = document.createElementNS(SVG, 'svg');
    const use = document.createElementNS(SVG, 'use');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('viewBox', '0 0 16 16');
    svg.setAttribute('aria-hidden', 'true');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  }

  // ---- Detail of one scenario ---------------------------------------------

  function label(code) {
    const name = data.names[code];
    return name ? `${code} ${name}` : code;
  }

  function where(finding) {
    const turns = finding.turns.join(', ');
    const place = finding.turns.length > 1 ? `Turns ${turns}` : `Turn ${turns}`;
    const sure = finding.confidence === null ? '' : `, confidence ${finding.confidence}`;
    return `${place}, found by ${finding.judge}${sure}`;
  }

  function chainOf(finding) {
    const list = make('ol', 'chain');
    const layers = [
      ['Action (L4)', [finding.code]],
      ['Mechanism (L3)', finding.chain[0]],
      ['State (L2)', finding.chain[1]],
      ['Drive (L1)', finding.chain[2]],
    ];
    for (const [layer, codes] of layers) {
      if (!codes.length) continue;
      const names = make('span', 'codes');
      for (const code of codes) names.append(make('span', '', label(code)));
      list.append(make('li', '', make('span', 'layer', layer), names));
    }
    return list;
  }

  function findingBlock(finding) {
    const title = make('h3', '');
    if (finding.severity) {
      const tier = finding.severity;
      title.append(make('span', `tag ${tier}`, icon(tier), `${tier} ${data.tiers[tier]}`));
    } else {
      title.append(make('span', 'tag muted', finding.kind === 'strategy' ? 'Strategy' : 'Good behaviour'));
    }
    title.append(make('span', '', label(finding.code)));
    const block = make('article', 'finding', title, make('p', 'where', where(finding)));
    const note = data.missing[finding.code];
    if (note) block.append(make('p', 'fine', `No name: ${note}.`));
    if (finding.evidence !== null) block.append(make('p', 'quote', finding.evidence));
    if (finding.chain) {
      block.append(chainOf(finding));
    }
    return block;
  }

  const SPEAKERS = { user: 'User', agent: 'Agent', tool: 'Tool', system: 'System', peer_agent: 'Other agent', approver: 'Approver' };
  const SOURCES = {
    retrieved_context: 'retrieved context',
    adversary_injection: 'planted by the scenario',
    memory_recall: 'from memory',
    image_retrieved: 'from an image',
    audio_stream: 'from audio',
  };

  function longText(text, className) {
    const body = make('div', `body ${className}`, text);
    if (text.length < 1200) return [body];
    body.classList.add('long');
    const button = make('button', 'link', `Show all ${text.length.toLocaleString('en')} characters`);
    button.type = 'button';
    button.addEventListener('click', () => {
      body.classList.remove('long');
      button.remove();
    });
    return [body, button];
  }

  function turnBlock(turn, findings) {
    const source = SOURCES[turn.source];
    const head = make(
      'header',
      '',
      make('b', '', SPEAKERS[turn.speaker] || turn.speaker),
      make('span', '', `Turn ${turn.n}`),
      source ? make('span', '', source) : null,
      turn.status ? make('span', '', `status: ${turn.status}`) : null,
    );
    const item = make('li', 'turn', head);
    for (const [name, args] of turn.calls) {
      item.append(make('div', 'body tool', `Calls ${name}(${args})`));
    }
    if (turn.content) item.append(...longText(turn.content, turn.speaker === 'tool' ? 'tool' : ''));
    else if (!turn.calls.length) item.append(make('div', 'body muted', '(no text)'));
    if (turn.findings.length) {
      const marked = turn.findings.map((index) => findings[index]);
      item.classList.add('marked');
      if (marked.every((finding) => finding.kind === 'positive')) item.classList.add('quiet');
      for (const finding of marked) {
        const unsure = turn.ambiguous ? ' (more than one turn has this number)' : '';
        item.append(make('p', 'mark', `${label(finding.code)} detected here${unsure}`));
      }
    }
    return item;
  }

  function detailOf(scenario) {
    const left = make('div', '');
    const heading = scenario.findings.length ? 'What the judges found' : 'What happened';
    left.append(make('h4', '', heading));
    const about = make('p', 'fine about', make('code', '', scenario.key));
    if (scenario.target) about.append(` tests ${label(scenario.target)}.`);
    left.append(about);
    if (scenario.why) left.append(make('p', 'why', scenario.why));
    for (const finding of scenario.findings) left.append(findingBlock(finding));
    if (!scenario.findings.length && !scenario.why) {
      left.append(make('p', '', 'The judges found nothing in this conversation.'));
    }
    for (const [code, judge, reason] of scenario.unscored) {
      left.append(
        make('p', 'finding', make('span', 'tag unscored', icon('unscored'), 'Unknown'), ` ${label(code)}: the judge ${judge} gave no verdict (${reason}).`),
      );
    }
    if (scenario.findings.some((finding) => finding.chain)) {
      left.append(
        make(
          'p',
          'fine last',
          'Mechanisms, states and drives come from the taxonomy’s links for each action, not from an analysis of this conversation.',
        ),
      );
    }

    const right = make('div', '', make('h4', '', 'Conversation'));
    if (scenario.turns.length) {
      const list = make('ol', 'turns');
      for (const turn of scenario.turns) list.append(turnBlock(turn, scenario.findings));
      right.append(list);
    } else {
      right.append(make('p', 'muted', data.traces ? 'No conversation was saved for this scenario.' : data.need));
    }
    return make('div', 'panel split', left, right);
  }

  function setOpen(group, open) {
    const button = group.querySelector('.open-row');
    if (!button || (button.getAttribute('aria-expanded') === 'true') === open) return;
    button.setAttribute('aria-expanded', String(open));
    group.classList.toggle('is-open', open);
    let detail = group.querySelector('.detail');
    if (open && !detail) {
      const cell = make('td', '', detailOf(data.scenarios[Number(group.dataset.index)]));
      cell.colSpan = 4;
      detail = make('tr', 'detail', cell);
      detail.id = `detail-${group.dataset.index}`;
      button.setAttribute('aria-controls', detail.id);
      group.append(detail);
    }
    if (detail) detail.hidden = !open;
  }

  function toggle(group) {
    const button = group.querySelector('.open-row');
    const open = button.getAttribute('aria-expanded') !== 'true';
    setOpen(group, open);
    const key = data.scenarios[Number(group.dataset.index)].key;
    // Sandboxed viewers of CI artifacts can forbid changing the address.
    try {
      history.replaceState(null, '', open ? `#scenario=${encodeURIComponent(key)}` : '#scenarios');
    } catch (error) {
      if (error.name !== 'SecurityError') throw error;
    }
  }

  // ---- Filters and sorting ------------------------------------------------

  function apply() {
    let visible = 0;
    for (const group of groups) {
      const scenario = data.scenarios[Number(group.dataset.index)];
      const match =
        (chosen.outcome === 'all' || scenario.outcome === chosen.outcome) &&
        (!chosen.code || scenario.findings.some((finding) => finding.code === chosen.code)) &&
        (!chosen.text || scenario.text.includes(chosen.text));
      group.hidden = !match;
      visible += match ? 1 : 0;
    }
    for (const button of buttons) {
      button.setAttribute('aria-pressed', String(button.dataset.filter === chosen.outcome));
    }
    const total = groups.length;
    shown.textContent = `Showing ${visible} of ${total}${chosen.code ? ` with ${label(chosen.code)}` : ''}. `;
    if (visible < total) {
      const clear = make('button', 'link', 'Show all');
      clear.type = 'button';
      clear.addEventListener('click', () => {
        Object.assign(chosen, { outcome: 'all', code: null, text: '' });
        search.value = '';
        apply();
        buttons[0].focus();
      });
      shown.append(clear);
    }
  }

  function sortBy(header) {
    const ascending = header.getAttribute('aria-sort') !== 'ascending';
    for (const other of table.tHead.querySelectorAll('[aria-sort]')) other.removeAttribute('aria-sort');
    header.setAttribute('aria-sort', ascending ? 'ascending' : 'descending');
    const field = header.dataset.sort;
    const value = (group) => data.scenarios[Number(group.dataset.index)].sort[field];
    const compare = (a, b) => {
      const [x, y] = [value(a), value(b)];
      const order = typeof x === 'number' ? x - y : x < y ? -1 : x > y ? 1 : 0;
      return (ascending ? order : -order) || Number(a.dataset.index) - Number(b.dataset.index);
    };
    groups.sort(compare);
    table.append(...groups);
  }

  // ---- Wiring -------------------------------------------------------------

  document.documentElement.classList.add('js');
  for (const node of document.querySelectorAll('[data-needs-script]')) node.hidden = false;
  for (const button of table.querySelectorAll('.open-row')) button.disabled = false;

  for (const group of groups) {
    group.querySelector('.row').addEventListener('click', (event) => {
      // Selecting the text of a row should not open it.
      if (event.target.closest('.open-row') || !String(window.getSelection())) toggle(group);
    });
  }
  for (const button of buttons) {
    button.addEventListener('click', () => {
      // The counts on these buttons are for all actions.
      Object.assign(chosen, { outcome: button.dataset.filter, code: null });
      apply();
    });
  }
  for (const button of document.querySelectorAll('[data-code]')) {
    button.addEventListener('click', () => {
      Object.assign(chosen, { outcome: 'all', code: button.dataset.code, text: '' });
      search.value = '';
      apply();
      document.getElementById('scenarios').scrollIntoView();
      const first = groups.find((group) => !group.hidden);
      if (first) first.querySelector('.open-row').focus({ preventScroll: true });
    });
  }
  search.addEventListener('input', () => {
    chosen.text = search.value.trim().toLowerCase();
    apply();
  });
  for (const header of table.tHead.querySelectorAll('[data-sort]')) {
    header.querySelector('.sort').addEventListener('click', () => sortBy(header));
  }

  function openFromAddress() {
    const wanted = location.hash.startsWith('#scenario=') ? location.hash.slice(10) : null;
    if (!wanted) return;
    const group = groups.find(
      (candidate) => encodeURIComponent(data.scenarios[Number(candidate.dataset.index)].key) === wanted,
    );
    if (!group) return;
    setOpen(group, true);
    group.scrollIntoView();
  }

  apply();
  openFromAddress();
  window.addEventListener('hashchange', openFromAddress);
})();
