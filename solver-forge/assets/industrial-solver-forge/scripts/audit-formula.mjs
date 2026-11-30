#!/usr/bin/env node
/**
 * audit-formula — a name-level alignment check between the declared model and the code.
 *
 * WHAT IT CAN PROVE
 *   Every symbol used in `domain.properties[].expression` that looks like a
 *   variable/parameter is *mentioned* in the solver source, and every declared
 *   state/output name appears there too. That catches the "文不对码" case where the
 *   report claims a radiation term and the code never computes one.
 *
 * WHAT IT CANNOT PROVE
 *   That the equations are implemented correctly, that the units line up, or that
 *   the term is not dead code. This is a linter, not a proof: a real formula/code
 *   audit needs a symbolic comparison (SymPy / CAS) against the model source.
 *   Say so when you cite it — an overstated audit is worse than none.
 *
 * Usage:
 *   node scripts/audit-formula.mjs --domain <domain.json> --solver <solver file> [--min-coverage 0.6] [--verbose]
 *
 * Exit codes: 0 coverage met · 1 below threshold · 2 usage or unreadable input.
 */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/** Parse `--key value` / `--flag` arguments. */
function parseArgs(argv) {
  const out = {};
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--')) continue;
    const key = token.slice(2);
    const next = argv[index + 1];
    if (next === undefined || next.startsWith('--')) out[key] = true;
    else {
      out[key] = next;
      index += 1;
    }
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
if (typeof args.domain !== 'string' || typeof args.solver !== 'string') {
  console.log('usage: node scripts/audit-formula.mjs --domain <domain.json> --solver <solver file> [--min-coverage 0.6] [--verbose]');
  process.exit(2);
}
const MIN_COVERAGE = Number(args['min-coverage'] ?? 0.6);

let domain;
let source;
try {
  domain = JSON.parse(readFileSync(resolve(String(args.domain)), 'utf8'));
  source = readFileSync(resolve(String(args.solver)), 'utf8');
} catch (error) {
  console.error(error.message);
  process.exit(2);
}

/** Symbols that are notation, not model identifiers. */
const NOISE = new Set([
  'dt', 'dT', 'd', 't', 'sum', 'exp', 'ln', 'log', 'min', 'max', 'abs', 'sqrt', 'pow', 'if', 'else',
  'and', 'or', 'not', 'eps', 'inf', 'dt_', 'h', 'i', 'j', 'k',
]);

/** Extract candidate identifiers from an expression. */
function symbolsOf(expression) {
  const cleaned = String(expression)
    .replace(/\|/gu, ' ')
    .replace(/[*/+\-^()<>=!,;[\]]/gu, ' ')
    .replace(/\b\d+(\.\d+)?\b/gu, ' ');
  const found = new Set();
  for (const token of cleaned.split(/\s+/u)) {
    const trimmed = token.replace(/^[._]+|[._]+$/gu, '');
    if (trimmed === '' || NOISE.has(trimmed)) continue;
    if (/^[A-Za-z_][A-Za-z0-9_.]*$/u.test(trimmed) || /[\u4e00-\u9fff]/u.test(trimmed)) found.add(trimmed);
  }
  return [...found];
}

const properties = domain.properties ?? [];
const declaredNames = (domain.variables ?? []).map((variable) => variable.name);
let failures = 0;

console.log(`domain : ${domain.id ?? '(no id)'}   solver: ${String(args.solver)}`);
console.log(`formulas declared: ${properties.length}   variables declared: ${declaredNames.length}\n`);

for (const property of properties) {
  const symbols = symbolsOf(property.expression ?? '');
  const present = symbols.filter((symbol) => source.includes(symbol));
  const missing = symbols.filter((symbol) => !source.includes(symbol));
  const coverage = symbols.length === 0 ? 1 : present.length / symbols.length;
  const ok = coverage >= MIN_COVERAGE;
  if (!ok) failures += 1;
  console.log(`${ok ? 'ok  ' : 'MISS'} ${String(property.id ?? '(no id)').padEnd(24)} coverage ${(coverage * 100).toFixed(0)}%  (${present.length}/${symbols.length})`);
  if (!ok || args.verbose === true) {
    console.log(`       expression: ${String(property.expression ?? '').slice(0, 160)}`);
    if (missing.length > 0) console.log(`       not found in solver: ${missing.join(', ')}`);
  }
}

const missingNames = declaredNames.filter((name) => !source.includes(name));
if (missingNames.length > 0) {
  failures += 1;
  console.log(`\nMISS declared variables absent from the solver source: ${missingNames.join(', ')}`);
  console.log('     (a metric the code never names cannot be reported under that name — see scripts/probe-metrics.mjs)');
}

console.log(failures === 0
  ? '\nRESULT: PASS  (name-level only — this is not a correctness proof)'
  : `\nRESULT: FAIL  (${failures} item(s) below the ${(MIN_COVERAGE * 100).toFixed(0)}% coverage threshold)`);
process.exit(failures === 0 ? 0 : 1);
