#!/usr/bin/env node
/**
 * probe-metrics — the three-layer same-name probe.
 *
 * A metric name typo does not fail loudly: the gate looks for `energyResidual`,
 * the solver reports `energy_residual`, the gate finds nothing, and "nothing"
 * counts as no violation. That is the single cheapest way to ship a solver whose
 * conservation gate never actually ran. This probe closes it by diffing the three
 * layers that must agree:
 *
 *   domain.json  variables[kind ∈ state|output].name ∪ gates[].metric
 *   solver       the keys of a committed run's metrics
 *   manifest     metrics[].name
 *
 * Usage:
 *   node scripts/probe-metrics.mjs --domain <domain.json> --run <runs/<runId>|metrics.json> [--manifest <manifest.json>] [--allow-extra a,b]
 *
 * Exit codes: 0 the three layers agree · 1 they do not · 2 usage or unreadable input.
 */

import { readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';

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
if (typeof args.domain !== 'string' || typeof args.run !== 'string') {
  console.log('usage: node scripts/probe-metrics.mjs --domain <domain.json> --run <runs/<runId>|metrics.json> [--manifest <manifest.json>] [--allow-extra a,b]');
  process.exit(2);
}

/** Read JSON with a readable failure. Tolerates a UTF-8 BOM (PowerShell writes one). */
function readJson(path, what) {
  try {
    const text = readFileSync(path, 'utf8');
    return JSON.parse(text.charCodeAt(0) === 0xfeff ? text.slice(1) : text);
  } catch (error) {
    console.error(`cannot read ${what} at ${path}: ${error.message}`);
    process.exit(2);
  }
}

/** Accept either a run directory or a metrics.json path. */
function metricsFile(target) {
  const absolute = resolve(target);
  if (statSync(absolute).isDirectory()) return join(absolute, 'metrics.json');
  return absolute;
}

const domain = readJson(resolve(args.domain), 'domain.json');
const metricsDoc = readJson(metricsFile(String(args.run)), 'metrics.json');
const metrics = metricsDoc.metrics ?? metricsDoc;

const declaredStates = (domain.variables ?? [])
  .filter((variable) => variable.kind === 'state' || variable.kind === 'output')
  .map((variable) => variable.name);
const declaredParams = (domain.variables ?? []).filter((variable) => variable.kind !== 'state' && variable.kind !== 'output').map((variable) => variable.name);
const gateMetrics = (domain.gates ?? []).map((gate) => gate.metric).filter((name) => typeof name === 'string');
const reported = Object.keys(metrics);
const allowExtra = typeof args['allow-extra'] === 'string' ? new Set(args['allow-extra'].split(',').map((s) => s.trim()).filter(Boolean)) : new Set();

const problems = [];

const declaredAll = new Set([...declaredStates, ...declaredParams]);
for (const name of gateMetrics) {
  if (!declaredAll.has(name)) problems.push(`gates[].metric "${name}" is not declared in variables[] — the gate can never read it`);
}
for (const name of declaredStates) {
  if (!reported.includes(name)) problems.push(`declared but never reported: "${name}" — a required gate on it will read "not measured"`);
}
for (const name of reported) {
  if (!declaredAll.has(name) && !allowExtra.has(name)) problems.push(`reported but never declared: "${name}" — nothing can gate it, and the unit is unknown`);
}
for (const conservation of domain.conservation ?? []) {
  const covered = (domain.gates ?? []).some((gate) => gate.check === 'conservation_residual');
  if (!covered) {
    problems.push(`conservation law "${conservation}" has no gate with check "conservation_residual"`);
    break;
  }
}

const width = Math.max(...[...declaredStates, ...reported, ...gateMetrics].map((name) => [...name].length), 8);
const rows = [];
const render = (name) => String(name).padEnd(width, ' ');
const all = new Set([...declaredStates, ...declaredParams, ...reported, ...gateMetrics]);
for (const name of all) {
  rows.push([
    render(name),
    declaredStates.includes(name) ? 'declared' : declaredParams.includes(name) ? 'param   ' : '        ',
    reported.includes(name) ? 'reported' : '        ',
    gateMetrics.includes(name) ? 'gated' : '     ',
    reported.includes(name) ? String(metrics[name]) : '',
  ].join('  '));
}

console.log(`domain : ${domain.id ?? '(no id)'} v${domain.version ?? '?'}  →  run metrics`);
console.log(`metric${' '.repeat(Math.max(width - 6, 0))}  domain    solver    gate     value`);
for (const row of rows) console.log(row);

if (typeof args.manifest === 'string') {
  const manifest = readJson(resolve(args.manifest), 'manifest.json');
  const manifestMetrics = new Set((manifest.metrics ?? []).map((metric) => metric.name));
  for (const name of declaredStates) {
    if (!manifestMetrics.has(name)) problems.push(`manifest.metrics does not declare "${name}" — the registry view will under-report`);
  }
}

if (problems.length === 0) {
  console.log('\nRESULT: PASS  (three layers agree)');
  process.exit(0);
}
console.log(`\n${problems.length} problem(s):`);
for (const problem of problems) console.log(`  - ${problem}`);
console.log('\nRESULT: FAIL');
process.exit(1);
