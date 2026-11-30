#!/usr/bin/env node
/**
 * check-branding — verify a system is a SimDex system, in the eight places that matter.
 *
 * WHY THIS IS A GATE AND NOT A STYLE NOTE
 *   The product name is how a log line, a page tab, an audit record and a workbench
 *   card all agree on "which system is this". When it drifts (Simdex, SIMDEX,
 *   "observation service"), nothing fails — you just lose the ability to answer the
 *   question mechanically, months later, during an incident.
 *
 * WHAT IT CHECKS (read-only)
 *   1. the mandated logo exists, and is the mandated bytes (181x141, 6,186 B, sha256 56b51037…)
 *   2. every `<title>` carries `SimDex`
 *   3. the expansion appears at least once (about page / README / contract)
 *   4. no forbidden spellings (Simdex / SIMDEX / SimDex AI / SimDex Pro / SimDex2)
 *   5. every `<img>` that points at the logo has alt="SimDex"
 *   6. the service identifier follows `simdex-<slug>` (when --slug is given)
 *
 * Usage:
 *   node scripts/check-branding.mjs <dir> [--slug simdex-boiler] [--name "锅炉燃烧决策支持系统"]
 *
 * Exit codes: 0 compliant · 1 violations · 2 usage / unreadable directory.
 */

import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { extname, join, resolve } from 'node:path';

const OFFICIAL = Object.freeze({
  file: 'simdex-logo.jpg',
  bytes: 6186,
  sha256: '56b51037f74b300d6d751796c1c0e53aeb2aac2efc2135b3134da1ea2d24efe4',
});

const EXPANSION = 'Simulation & Intelligent Model-based Decision EXecution';
const TEXT_EXT = new Set(['.html', '.htm', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.py', '.md', '.json', '.vue', '.svelte']);
const SKIP_DIRS = new Set(['node_modules', '.git', '.simuforge', 'dist', 'build', 'coverage', '__pycache__']);

/** Parse `--key value` / `--flag` arguments. */
function parseArgs(argv) {
  const out = { dirs: [] };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[index + 1];
      if (next === undefined || next.startsWith('--')) out[key] = true;
      else {
        out[key] = next;
        index += 1;
      }
    } else out.dirs.push(token);
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
if (args.dirs.length === 0 || args.help === true) {
  console.log('usage: node scripts/check-branding.mjs <dir> [--slug simdex-<domain>] [--name "<系统名称>"]');
  process.exit(2);
}
const ROOT = resolve(args.dirs[0]);
try {
  if (!statSync(ROOT).isDirectory()) throw new Error('not a directory');
} catch (error) {
  console.error(`cannot read ${ROOT}: ${error.message}`);
  process.exit(2);
}

/** Walk a tree, skipping the directories that never hold product text. */
function walk(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (SKIP_DIRS.has(entry.name)) continue;
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const files = walk(ROOT);
const rel = (path) => path.slice(ROOT.length).replace(/^[\\/]/u, '').replace(/\\/gu, '/');
const problems = [];
const notes = [];

// 1. the mandated logo
const logos = files.filter((path) => path.endsWith(OFFICIAL.file));
if (logos.length === 0) {
  problems.push(`no ${OFFICIAL.file} anywhere under ${ROOT} — copy templates/${OFFICIAL.file} into the web root`);
} else {
  for (const path of logos) {
    const bytes = readFileSync(path);
    const digest = createHash('sha256').update(bytes).digest('hex');
    if (bytes.length !== OFFICIAL.bytes || digest !== OFFICIAL.sha256) {
      problems.push(`${rel(path)} is not the mandated asset (${bytes.length} B, sha256 ${digest.slice(0, 12)}…; expected ${OFFICIAL.bytes} B, ${OFFICIAL.sha256.slice(0, 12)}…)`);
    } else {
      notes.push(`logo ok: ${rel(path)}`);
    }
  }
}

// 2-5. text checks
const texts = [];
for (const path of files) {
  if (!TEXT_EXT.has(extname(path).toLowerCase())) continue;
  let body;
  try {
    body = readFileSync(path, 'utf8');
  } catch {
    continue;
  }
  if (body.charCodeAt(0) === 0xfeff) body = body.slice(1);
  texts.push({ path, body });
}

const titles = [];
for (const { path, body } of texts) {
  for (const match of body.matchAll(/<title>([\s\S]*?)<\/title>/gu)) titles.push({ path, body, title: match[1].trim() });
}
if (titles.length === 0) {
  notes.push('no <title> found (a service or library only — fine if the UI lives elsewhere)');
}
for (const { path, body, title } of titles) {
  if (/\$\{/u.test(title)) {
    // A template literal cannot contain the literal word; the honest check is that the
    // same file carries a brand constant whose value is SimDex.
    if (/['"`]SimDex['"`]/u.test(body)) notes.push(`${rel(path)}: <title> is a template literal resolved from a SimDex brand constant`);
    else problems.push(`${rel(path)}: <title>${title}</title> is a template literal, but the file defines no 'SimDex' constant`);
    continue;
  }
  if (!/SimDex/u.test(title)) problems.push(`${rel(path)}: <title>${title}</title> does not carry "SimDex"`);
}

const hasExpansion = texts.some(({ body }) => body.includes(EXPANSION));
if (!hasExpansion) problems.push(`the expansion "${EXPANSION}" appears nowhere (about page / README / contract must carry it once)`);

const FORBIDDEN = [
  ['Simdex', /(^|[^A-Za-z_])Simdex(?![A-Za-z_])/gu],
  ['SIMDEX', /(^|[^A-Za-z_])SIMDEX(?![A-Za-z_])/gu],
  ['SimDEX', /(^|[^A-Za-z_])SimDEX(?![A-Za-z_])/gu],
  ['SimDex AI', /SimDex\s+AI/gu],
  ['SimDex Pro', /SimDex\s+Pro/gu],
  ['SimDex2', /SimDex\s?2(?![0-9])/gu],
];
for (const { path, body } of texts) {
  for (const [label, pattern] of FORBIDDEN) {
    if (pattern.test(body)) problems.push(`${rel(path)}: forbidden brand spelling "${label}"`);
    pattern.lastIndex = 0;
  }
}

for (const { path, body } of texts) {
  for (const match of body.matchAll(/<img\b[^>]*>/gu)) {
    const tag = match[0];
    if (!tag.includes(OFFICIAL.file)) continue;
    if (!/alt\s*=\s*["']SimDex["']/u.test(tag)) problems.push(`${rel(path)}: <img> pointing at ${OFFICIAL.file} has no alt="SimDex"`);
  }
}

// 6. service identifier
if (typeof args.slug === 'string') {
  const slug = args.slug;
  if (!/^simdex-[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(slug)) {
    problems.push(`--slug "${slug}" does not match simdex-<domain-slug>`);
  }
  const present = texts.some(({ body }) => body.includes(slug));
  if (!present) problems.push(`the slug "${slug}" appears nowhere (service id / audit ref / workbench record must carry it)`);
  else notes.push(`slug ok: ${slug}`);
} else {
  notes.push('no --slug given: the service-identifier check was skipped');
}

// name (optional, informational)
if (typeof args.name === 'string') {
  const short = `SimDex · ${args.name}`;
  const present = texts.some(({ body }) => body.includes(args.name));
  if (!present) problems.push(`--name "${args.name}" appears nowhere; the system name must live in the brand constants`);
  else notes.push(`short name expected in UI: "${short}"`);
}

console.log(`branding check: ${ROOT}`);
for (const note of notes) console.log(`  ok   ${note}`);
if (problems.length === 0) {
  console.log(`\nRESULT: PASS  (${titles.length} title(s), ${texts.length} text file(s) scanned)`);
  process.exit(0);
}
console.log(`\n${problems.length} violation(s):`);
for (const problem of problems) console.log(`  - ${problem}`);
console.log('\nRESULT: FAIL  (see references/16-naming-and-branding.md)');
process.exit(1);
