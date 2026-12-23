// SPDX-License-Identifier: Apache-2.0
// Copies content/ to dist/, filling the placeholders from site.config.mjs.
// The site has no framework and no runtime JavaScript; this script only
// substitutes three values and drops the repository link until REPO_URL is set.

import {
  cpSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { DOCS_URL, REPO_URL, SITE_URL } from './site.config.mjs';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const TEXT_EXTENSIONS = ['.html', '.xml', '.txt'];
const REPO_BLOCK = /[ \t]*<!-- repo:start -->[\s\S]*?<!-- repo:end -->[ \t]*\n?/g;

/** Returns the page text with the config values filled in. */
export function render(text, config) {
  const withoutRepo = config.repoUrl
    ? text.replace(/[ \t]*<!-- repo:(?:start|end) -->[ \t]*\n?/g, '')
    : text.replace(REPO_BLOCK, '');
  return withoutRepo
    .replaceAll('{{SITE_URL}}', config.siteUrl)
    .replaceAll('{{DOCS_URL}}', config.docsUrl)
    .replaceAll('{{REPO_URL}}', config.repoUrl);
}

function filesIn(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? filesIn(path) : [path];
  });
}

/** Builds the site into outDir and returns the list of files written. */
export function build(outDir = join(root, 'dist'), config = {}) {
  const values = { siteUrl: SITE_URL, docsUrl: DOCS_URL, repoUrl: REPO_URL, ...config };
  rmSync(outDir, { recursive: true, force: true });
  mkdirSync(outDir, { recursive: true });
  cpSync(join(root, 'content'), outDir, { recursive: true });
  for (const file of filesIn(outDir)) {
    if (!TEXT_EXTENSIONS.some((extension) => file.endsWith(extension))) continue;
    writeFileSync(file, render(readFileSync(file, 'utf8'), values));
  }
  return filesIn(outDir);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const written = build();
  console.log(`built ${written.length} files into dist/`);
}
