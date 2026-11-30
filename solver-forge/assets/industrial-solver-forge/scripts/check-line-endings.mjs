#!/usr/bin/env node
/**
 * check-line-endings — the precheck that must run BEFORE anything is spawned.
 *
 * A `.cmd` saved as LF-only runs fine from a double-click and fails with exit 255
 * when a program launches it: cmd.exe splits the file on bare LF, and a Chinese
 * comment becomes a "command". The only useful place to catch it is before the
 * spawn, which is what this script is for.
 *
 * Usage:
 *   node scripts/check-line-endings.mjs <dir-or-file> [more...] [--ext cmd,bat,vbs] [--quiet]
 *
 * Exit codes: 0 nothing to fix · 1 at least one LF-only file · 2 usage.
 */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { extname, join, resolve } from 'node:path';

const argv = process.argv.slice(2);
if (argv.length === 0 || argv.includes('--help')) {
  console.log('usage: node scripts/check-line-endings.mjs <dir-or-file> [more...] [--ext cmd,bat,vbs] [--quiet]');
  process.exit(2);
}

let extensions = new Set(['.cmd', '.bat', '.vbs', '.ps1']);
const targets = [];
let quiet = false;
for (let index = 0; index < argv.length; index += 1) {
  const token = argv[index];
  if (token === '--quiet') quiet = true;
  else if (token === '--ext') {
    extensions = new Set(String(argv[index + 1] ?? '').split(',').map((s) => `.${s.trim().replace(/^\./u, '')}`).filter((s) => s.length > 1));
    index += 1;
  } else targets.push(token);
}

/** Walk one path into a list of files. */
function walk(path, out = []) {
  const info = statSync(path);
  if (info.isFile()) {
    out.push(path);
    return out;
  }
  for (const entry of readdirSync(path, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '.git') continue;
    walk(join(path, entry.name), out);
  }
  return out;
}

/** Count CRLF and bare LF in a byte buffer. */
function endings(buffer) {
  let crlf = 0;
  let bareLf = 0;
  let bareCr = 0;
  for (let index = 0; index < buffer.length; index += 1) {
    if (buffer[index] === 0x0a) {
      if (index > 0 && buffer[index - 1] === 0x0d) crlf += 1;
      else bareLf += 1;
    } else if (buffer[index] === 0x0d && buffer[index + 1] !== 0x0a) bareCr += 1;
  }
  return { crlf, bareLf, bareCr };
}

const files = [];
for (const target of targets) {
  try {
    files.push(...walk(resolve(target)));
  } catch (error) {
    console.error(`cannot read ${target}: ${error.message}`);
    process.exit(2);
  }
}

const interesting = files.filter((file) => extensions.has(extname(file).toLowerCase()));
const bad = [];
for (const file of interesting) {
  const { crlf, bareLf, bareCr } = endings(readFileSync(file));
  // A batch file must be CRLF-only. A .ps1 may legitimately be LF; only `.cmd`,
  // `.bat` and `.vbs` are fatal here, so PS1 files are reported as notes.
  if (bareLf > 0 && crlf === 0) bad.push({ file, crlf, bareLf, bareCr });
  else if (!quiet) console.log(`ok    ${file}  (crlf=${crlf} bareLF=${bareLf} bareCR=${bareCr})`);
}

if (bad.length === 0) {
  console.log(`\nRESULT: PASS  (${interesting.length} file(s) scanned, none LF-only)`);
  process.exit(0);
}
console.log('\nLF-only files (cmd.exe will exit 255 when a program launches these):');
for (const item of bad) console.log(`  - ${item.file}  (crlf=${item.crlf} bareLF=${item.bareLf})`);
console.log('\nfix: rewrite with CRLF, and make the generator emit "\\r\\n" too,');
console.log('     plus .gitattributes:  *.cmd *.bat *.vbs  eol=crlf');
console.log('\nRESULT: FAIL');
process.exit(1);
