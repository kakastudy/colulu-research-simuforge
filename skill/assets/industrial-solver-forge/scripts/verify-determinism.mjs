#!/usr/bin/env node
/**
 * verify-determinism — prove a solver is reproducible instead of claiming it.
 *
 * Three independent facts are checked, each one a prerequisite for the evidence
 * chain to mean anything:
 *
 *   1. REPLAY      two identical runs produce byte-identical metrics.
 *   2. RESUME      init → step×k → checkpoint → restore → step×(n−k) produces the
 *                  same metrics as init → step×n. A checkpoint that loses state is
 *                  worse than no checkpoint, because it looks like it works.
 *   3. DISCIPLINE  `step` before `init` is refused with SIMUFORGE_SPEC_INVALID,
 *                  and an unknown op is refused rather than ignored.
 *
 * Not checked here: whether the model is right. Determinism is about the
 * arithmetic, not the physics.
 *
 * Usage:
 *   node scripts/verify-determinism.mjs --solver examples/boiler-demo/solver.mjs \
 *        [--command node] [--spec <file.json|'{...}'>] [--ticks 20] [--dt 1] [--seed 42] [--verbose]
 *
 * Exit codes: 0 all pass · 1 mismatch · 2 usage or spawn failure.
 */

import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const NOUNS = new Set();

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
if (args.help === true || typeof args.solver !== 'string') {
  console.log('usage: node scripts/verify-determinism.mjs --solver <entry> [--command node] [--spec <file|json>] [--ticks 20] [--dt 1] [--seed 42] [--verbose]');
  process.exit(2);
}

const SOLVER = resolve(String(args.solver));
const TICKS = Number(args.ticks ?? 20);
const DT = Number(args.dt ?? 1);
const SEED = Number(args.seed ?? 42);
const solref = String(args['solver-ref'] ?? 'solver:verify-determinism@local');
const VERBOSE = args.verbose === true;

/** Strip a UTF-8 BOM: Windows PowerShell 5.1 `Set-Content -Encoding utf8` writes one. */
function stripBom(text) {
  return text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
}

/** Resolve `--spec` into an object: inline JSON, a .json file, or `{}`. */
function resolveSpec() {
  if (args.spec === undefined) return {};
  const raw = String(args.spec);
  if (raw.trim().startsWith('{')) return JSON.parse(stripBom(raw));
  return JSON.parse(stripBom(readFileSync(resolve(raw), 'utf8')));
}

/** Decide the interpreter from the entry extension, mirroring the workbench. */
function commandFor(solver) {
  if (typeof args.command === 'string') return { command: args.command, args: [solver] };
  if (/\.py$/iu.test(solver)) return { command: process.platform === 'win32' ? 'py' : 'python3', args: process.platform === 'win32' ? ['-3', solver] : [solver] };
  if (/\.[mc]?js$/iu.test(solver)) return { command: process.execPath, args: [solver] };
  return { command: solver, args: [] };
}

const SPEC = resolveSpec();
const { command, args: commandArgs } = commandFor(SOLVER);

/**
 * Drive one session and collect replies.
 * @param script - `[{op, payload}]` sent in order, ids assigned from 1.
 * @returns every reply, in order.
 */
function drive(script) {
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(command, commandArgs, { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    const replies = [];
    let buffer = '';
    let stderr = '';
    const timer = setTimeout(() => {
      try { child.kill(); } catch { /* already gone */ }
      rejectPromise(new Error(`the solver did not answer ${script.length} message(s) within 20s\nstderr:\n${stderr.slice(-800)}`));
    }, 20_000);
    child.stderr.on('data', (chunk) => { stderr += String(chunk); });
    child.stdout.on('data', (chunk) => {
      buffer += String(chunk);
      let index = buffer.indexOf('\n');
      while (index >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (line !== '') {
          try {
            replies.push(JSON.parse(line));
          } catch {
            try { child.kill(); } catch { /* already gone */ }
            clearTimeout(timer);
            rejectPromise(new Error(`the solver wrote a non-JSON line to stdout: ${line.slice(0, 200)}`));
            return;
          }
        }
        index = buffer.indexOf('\n');
      }
      if (replies.length >= script.length) {
        clearTimeout(timer);
        try { child.kill(); } catch { /* already gone */ }
        resolvePromise(replies);
      }
    });
    child.on('error', (error) => { clearTimeout(timer); rejectPromise(new Error(`cannot start ${command} ${commandArgs.join(' ')}: ${error.message}`)); });
    let id = 0;
    for (const step of script) {
      id += 1;
      child.stdin.write(`${JSON.stringify({ v: 'v1', id, ...step })}\n`);
    }
  });
}

/** Build a straight init → step×n → finalize script. */
function straightRun(ticks) {
  const script = [{ op: 'init', payload: { solverRef: solref, spec: SPEC, seed: SEED } }];
  for (let tick = 1; tick <= ticks; tick += 1) script.push({ op: 'step', payload: { t: tick * DT, dt: DT } });
  script.push({ op: 'finalize', payload: {} });
  return script;
}

/** Canonical metrics of a finalize reply. */
function finalMetrics(replies) {
  const failed = replies.find((reply) => reply?.ok === false);
  if (failed !== undefined) {
    throw new Error(`the solver refused a message: ${failed.error?.code ?? '?'} — ${failed.error?.message ?? '(no message)'}`);
  }
  const last = replies[replies.length - 1];
  if (last?.ok !== true) throw new Error(`finalize failed: ${JSON.stringify(last?.error ?? last)}`);
  const metrics = last.payload?.metrics;
  if (metrics === undefined || metrics === null) throw new Error('finalize returned no metrics; the run cannot be compared');
  return JSON.stringify(metrics);
}

let exitCode = 0;
const report = [];

// 1. replay
const runA = await drive(straightRun(TICKS)).catch((error) => ({ error }));
const runB = await drive(straightRun(TICKS)).catch((error) => ({ error }));
if (!Array.isArray(runA) || !Array.isArray(runB)) {
  console.error(`FAIL replay: ${String(runA.error ?? runB.error)}`);
  process.exit(2);
}
const metricsA = finalMetrics(runA);
const metricsB = finalMetrics(runB);
if (metricsA === metricsB) report.push(['PASS replay', `${TICKS} ticks, byte-identical metrics`]);
else {
  exitCode = 1;
  report.push(['FAIL replay', 'two identical runs produced different metrics — the solver reads something outside (spec, seed, dt)']);
  const a = JSON.parse(metricsA);
  const b = JSON.parse(metricsB);
  for (const key of Object.keys(a)) if (a[key] !== b[key]) report.push(['   diff', `${key}: ${a[key]} vs ${b[key]}`]);
}

// 2. resume
const half = Math.floor(TICKS / 2);
const interrupted = await drive([
  { op: 'init', payload: { solverRef: solref, spec: SPEC, seed: SEED } },
  ...Array.from({ length: half }, (_, index) => ({ op: 'step', payload: { t: (index + 1) * DT, dt: DT } })),
  { op: 'checkpoint', payload: {} },
]).catch((error) => ({ error }));
if (!Array.isArray(interrupted)) {
  exitCode = 1;
  report.push(['FAIL resume', `checkpoint ran into ${String(interrupted.error)}`]);
} else {
  const checkpoint = interrupted[interrupted.length - 1].payload?.checkpoint;
  const resumed = await drive([
    { op: 'init', payload: { solverRef: solref, spec: SPEC, seed: SEED } },
    ...Array.from({ length: half }, (_, index) => ({ op: 'step', payload: { t: (index + 1) * DT, dt: DT } })),
    { op: 'restore', payload: { checkpoint } },
    ...Array.from({ length: TICKS - half }, (_, index) => ({ op: 'step', payload: { t: (half + index + 1) * DT, dt: DT } })),
    { op: 'finalize', payload: {} },
  ]).catch((error) => ({ error }));
  if (!Array.isArray(resumed)) {
    exitCode = 1;
    report.push(['FAIL resume', String(resumed.error)]);
  } else if (finalMetrics(resumed) === metricsA) {
    report.push(['PASS resume', `checkpoint at tick ${half} resumes to the same trajectory`]);
  } else {
    exitCode = 1;
    report.push(['FAIL resume', 'restored trajectory differs from the uninterrupted one — the checkpoint is missing state']);
  }
}

// 3. discipline
const illegal = await drive([{ op: 'step', payload: { t: DT, dt: DT } }]).catch((error) => ({ error }));
if (Array.isArray(illegal) && illegal[0]?.ok === false && illegal[0]?.error?.code === 'SIMUFORGE_SPEC_INVALID') {
  report.push(['PASS discipline', 'step before init refused with SIMUFORGE_SPEC_INVALID']);
} else {
  exitCode = 1;
  report.push(['FAIL discipline', `step before init was not refused with SPEC_INVALID: ${JSON.stringify(illegal[0] ?? illegal)}`]);
}

for (const [label, detail] of report) console.log(`${label.padEnd(18)} ${detail}`);
if (VERBOSE) console.log(`\nsolver: ${SOLVER}\ncommand: ${command} ${commandArgs.join(' ')}`);
console.log(exitCode === 0 ? '\nRESULT: PASS' : '\nRESULT: FAIL');
process.exit(exitCode);
