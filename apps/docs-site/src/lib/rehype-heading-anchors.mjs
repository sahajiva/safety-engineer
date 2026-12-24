// SPDX-License-Identifier: Apache-2.0
// Lets a markdown heading set its own anchor: `### Tcl07 Credential exfiltration {#tcl07}`
// renders as <h3 id="tcl07">Tcl07 Credential exfiltration</h3>. The generated
// taxonomy pages use it so each ID keeps the short anchor that the registry's
// source_doc_url values point at, while the heading (and the right-hand
// "On this page" index) shows the ID and its name. It runs before Astro
// collects headings, and Astro keeps an id that is already set.

const ANCHOR = /\s*\{#([A-Za-z0-9_-]+)\}\s*$/;
const HEADING = /^h[1-6]$/;

function visit(node) {
  if (node.type === 'element' && HEADING.test(node.tagName)) {
    const last = node.children.at(-1);
    if (last && last.type === 'text') {
      const match = last.value.match(ANCHOR);
      if (match) {
        last.value = last.value.slice(0, match.index);
        node.properties = { ...node.properties, id: match[1] };
      }
    }
    return;
  }
  for (const child of node.children ?? []) visit(child);
}

/** Rehype plugin: see the comment at the top of this file. */
export function rehypeHeadingAnchors() {
  return (tree) => visit(tree);
}
