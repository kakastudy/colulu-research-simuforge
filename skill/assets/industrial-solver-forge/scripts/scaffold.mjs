#!/usr/bin/env node
/**
 * scaffold — turn "a new domain" into four files that already obey the contracts.
 *
 * The order this scaffold encodes is the whole point: contract first, then an
 * echo solver, then the physics. The generated solver REPORTS the declared metrics
 * and computes a trivial relaxation, so the three-layer name probe and the gate
 * plumbing can be proven before a single physical term is written.
 *
 * Usage:
 *   node scripts/scaffold.mjs --id <domain-id> --name "<display name>" --out <dir> [--nodes a,b,c] [--force]
 *
 * Produces: domain.json, manifest.json, solver.mjs, gate-criteria.json, README.md
 */

import { mkdirSync, writeFileSync, existsSync } from 'node:fs';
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
if (typeof args.id !== 'string' || typeof args.out !== 'string') {
  console.log('usage: node scripts/scaffold.mjs --id <domain-id> --name "<display name>" --out <dir> [--nodes a,b,c] [--force]');
  process.exit(2);
}
const ID = String(args.id);
if (!/^[a-z][a-z0-9-]*$/u.test(ID)) {
  console.error(`domain id "${ID}" violates ^[a-z][a-z0-9-]*$ — the registry will reject it`);
  process.exit(2);
}
const NAME = String(args.name ?? ID);
const OUT = resolve(String(args.out));
const NODES = String(args.nodes ?? 'unit-a,unit-b,unit-c').split(',').map((s) => s.trim()).filter(Boolean);
const VERSION = '0.1.0';

if (existsSync(OUT) && args.force !== true) {
  const existing = ['domain.json', 'manifest.json', 'solver.mjs', 'gate-criteria.json'].filter((file) => existsSync(join(OUT, file)));
  if (existing.length > 0) {
    console.error(`${OUT} already holds ${existing.join(', ')}; pass --force to overwrite`);
    process.exit(2);
  }
}
mkdirSync(OUT, { recursive: true });

const stateNames = NODES.map((node) => `T.${node}`);

const domain = {
  id: ID,
  name: NAME,
  version: VERSION,
  solverProtocol: 'v1',
  variables: [
    ...stateNames.map((name) => ({ name, unit: 'degC', kind: 'state', range: { min: -50, max: 2000 } })),
    { name: '能量残差', unit: '1', kind: 'output' },
    { name: '最大温度', unit: 'degC', kind: 'output', range: { min: -50, max: 2000 } },
    { name: '子步数', unit: '1', kind: 'output' },
    { name: 'C.unit', unit: 'MJ/K', kind: 'param', range: { min: 0.01, max: 1e4 } },
    { name: 'UA.link', unit: 'MW/K', kind: 'param', range: { min: 1e-4, max: 1e3 } },
    { name: 'Q.input', unit: 'MW', kind: 'param', range: { min: -1e3, max: 1e3 } },
    { name: 'T.ambient', unit: 'degC', kind: 'param', range: { min: -50, max: 80 } },
  ],
  conservation: ['energy'],
  topology: {
    nodes: NODES.map((node, index) => ({ id: node, x: index * 2, y: 0 })),
    edges: NODES.slice(1).map((node, index) => ({ from: NODES[index], to: node, kind: 'stream' })),
  },
  gates: [
    { id: 'no_nan_inf', check: 'no_nan_inf', required: true },
    { id: 'energy_conserved', check: 'conservation_residual', metric: '能量残差', op: '<=', threshold: 0.02, required: true },
    { id: 'temperature_limit', metric: '最大温度', op: '<=', threshold: 1200, required: true },
  ],
  properties: [
    { id: 'lumped_chain', expression: 'C dT/dt = Q.input + sum(UA.link * (T.neighbour - T))', unit: 'MW' },
  ],
  operators: [{ id: 'explicit_euler', order: 1, note: 'sub-steps to <= 5% of the fastest relaxation time' }],
  couplings: [],
};

const manifest = {
  schemaVersion: 1,
  name: ID,
  version: VERSION,
  solverRef: `solver:${ID}@${VERSION}`,
  protocol: 'stdio-json-lines',
  protocolVersion: 'v1',
  entry: 'solver.mjs',
  runtime: { command: 'node', args: [] },
  determinism: { seed: 42, floatMode: 'strict' },
  deps: { node: '18' },
  ops: ['init', 'step', 'checkpoint', 'restore', 'finalize'],
  deterministic: true,
  metrics: [
    ...stateNames.map((name) => ({ name, unit: 'degC', direction: 'target' })),
    { name: '能量残差', unit: '1', direction: 'minimise' },
    { name: '最大温度', unit: 'degC', direction: 'minimise' },
    { name: '子步数', unit: '1', direction: 'target' },
  ],
};

const criteria = [
  { id: 'no_nan_inf', check: 'no_nan_inf', required: true },
  { id: 'energy_conserved', check: 'conservation_residual', metric: '能量残差', op: '<=', value: 0.02, required: true },
  { id: 'temperature_limit', metric: '最大温度', op: '<=', value: 1200, required: true },
];

const solver = `#!/usr/bin/env node
/**
 * ${ID} solver — echo scaffold. Protocol: stdio-json-lines v1.
 *
 * THIS FILE IS DELIBERATELY DUMB. It carries the protocol plumbing (five ops,
 * sub-stepping, conservation bookkeeping, finiteness, error codes, determinism)
 * and one placeholder equation. Replace advance() and metrics() with the real
 * physics — do not touch the loop, and do not change the metric NAMES: the domain
 * contract and the gate read those names.
 *
 * Generated by scripts/scaffold.mjs for domain "${ID}".
 */

import { createInterface } from 'node:readline';
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const PROTOCOL_VERSION = 'v1';
const CEILING_FRACTION = 0.05;

const STATES = ${JSON.stringify(stateNames)};

const FIELDS = ['C.unit', 'UA.link', 'Q.input', 'T.ambient', ...STATES];

export class Plant {
  constructor(spec) {
    for (const key of FIELDS) {
      const value = Number(spec?.[key]);
      if (!Number.isFinite(value)) throw new TypeError(\`spec["\${key}"] must be a finite number\`);
      this[key] = value;
    }
    if (this['C.unit'] <= 0) throw new RangeError('C.unit must be positive');
    this.time = 0;
    this.steps = 0;
    this.substeps = 0;
    this.seedEnergy = 0;
    this.initial = STATES.map((name) => this[name]);
    this._residual = 0;
  }

  /** Fastest relaxation time of the chain, seconds. Replace with your own. */
  tauMin() {
    const row = Math.abs(this['UA.link']);
    return row > 0 ? this['C.unit'] / row : Infinity;
  }

  assumedStepCeiling() {
    const tau = this.tauMin();
    return Number.isFinite(tau) && tau > 0 ? CEILING_FRACTION * tau : 1;
  }

  /** REPLACE ME: one placeholder relaxation toward ambient plus the input power. */
  advance(dt) {
    const ceiling = this.assumedStepCeiling();
    const count = Math.max(1, Math.ceil(dt / ceiling));
    const h = dt / count;
    for (let index = 0; index < count; index += 1) {
      for (let slot = 0; slot < STATES.length; slot += 1) {
        const name = STATES[slot];
        const neighbour = STATES[slot + 1] === undefined ? this['T.ambient'] : this[STATES[slot + 1]];
        const flux = this['Q.input'] / STATES.length + this['UA.link'] * (neighbour - this[name]);
        this[name] += (flux / this['C.unit']) * h;
        this.seedEnergy += flux * h;
      }
    }
    this.time += dt;
    this.steps += 1;
    this.substeps += count;
    let stored = 0;
    for (let slot = 0; slot < STATES.length; slot += 1) stored += this['C.unit'] * (this[STATES[slot]] - this.initial[slot]);
    this._residual = Math.abs(this.seedEnergy - stored) / Math.max(Math.abs(this.seedEnergy), 1e-9);
  }

  metrics() {
    const out = {};
    for (const name of STATES) out[name] = this[name];
    out['能量残差'] = this._residual;
    out['最大温度'] = Math.max(...STATES.map((name) => this[name]));
    out['子步数'] = this.substeps;
    return out;
  }
}

export function createSession() {
  const state = { plant: null, solverRef: null, seed: null };

  function init(payload) {
    const solverRef = payload?.solverRef;
    if (typeof solverRef !== 'string' || solverRef === '') {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'init requires solverRef' } };
    }
    const supplied = payload?.spec;
    if (supplied === null || typeof supplied !== 'object') {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'init requires a spec object; there is no silent default plant' } };
    }
    try {
      state.plant = new Plant(supplied);
    } catch (error) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: \`unusable spec: \${String(error?.message ?? error)}\` } };
    }
    state.solverRef = solverRef;
    state.seed = payload?.seed ?? null;
    return {
      ok: true,
      payload: {
        solverRef,
        dt: 1,
        nodes: ${JSON.stringify(NODES)},
        metrics: Object.keys(state.plant.metrics()),
        networkSource: 'supplied',
        stableStep: state.plant.assumedStepCeiling(),
      },
    };
  }

  function step(payload) {
    if (state.plant === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'step before init' } };
    if (typeof payload?.t !== 'number' || !Number.isFinite(payload.t)) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'step requires a numeric t' } };
    }
    const dt = payload?.dt ?? 1;
    if (typeof dt !== 'number' || !Number.isFinite(dt) || dt <= 0) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'dt must be a positive number' } };
    }
    state.plant.advance(dt);
    const metrics = state.plant.metrics();
    for (const [key, value] of Object.entries(metrics)) {
      if (!Number.isFinite(value)) return { ok: false, error: { code: 'SIMUFORGE_NUMERIC', message: \`metric \${key} is not finite\` } };
    }
    return { ok: true, payload: { t: state.plant.time, metrics } };
  }

  function checkpoint() {
    if (state.plant === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'checkpoint before init' } };
    const snapshot = { solverRef: state.solverRef, seed: state.seed, step: state.plant.steps, time: state.plant.time, substeps: state.plant.substeps, seedEnergy: state.plant.seedEnergy, states: {}, initial: state.plant.initial };
    for (const name of STATES) snapshot.states[name] = state.plant[name];
    for (const key of ['C.unit', 'UA.link', 'Q.input', 'T.ambient']) snapshot[key.replace('.', '_')] = state.plant[key];
    return { ok: true, payload: { checkpoint: snapshot } };
  }

  function restore(payload) {
    if (state.plant === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'restore before init' } };
    const snapshot = payload?.checkpoint;
    if (snapshot === null || typeof snapshot !== 'object' || typeof snapshot.states !== 'object') {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'restore requires a checkpoint with a states object' } };
    }
    if (snapshot.solverRef !== state.solverRef) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'the checkpoint belongs to another solverRef' } };
    }
    for (const name of STATES) {
      const value = Number(snapshot.states[name]);
      if (!Number.isFinite(value)) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: \`checkpoint states["\${name}"] is not a finite number\` } };
      state.plant[name] = value;
    }
    if (Array.isArray(snapshot.initial) && snapshot.initial.length === STATES.length) state.plant.initial = snapshot.initial.map(Number);
    for (const [key, field] of [['C_unit', 'C.unit'], ['UA_link', 'UA.link'], ['Q_input', 'Q.input'], ['T_ambient', 'T.ambient']]) {
      if (Number.isFinite(Number(snapshot[key]))) state.plant[field] = Number(snapshot[key]);
    }
    state.plant.time = Number(snapshot.time ?? 0);
    state.plant.steps = Number(snapshot.step ?? 0);
    state.plant.substeps = Number(snapshot.substeps ?? 0);
    state.plant.seedEnergy = Number(snapshot.seedEnergy ?? 0);
    return { ok: true, payload: { t: state.plant.time } };
  }

  function finalize() {
    if (state.plant === null) return { ok: true, payload: { steps: 0, simulatedSec: 0 } };
    return { ok: true, payload: { steps: state.plant.steps, simulatedSec: state.plant.time, metrics: state.plant.metrics() } };
  }

  const handlers = { init, step, checkpoint, restore, finalize };
  return {
    init, step, checkpoint, restore, finalize,
    handle(operation, payload) {
      const handler = handlers[operation];
      if (handler === undefined) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: \`unknown op: \${String(operation)}\` } };
      return handler(payload);
    },
  };
}

function invokedAsEntry() {
  try {
    return realpathSync(process.argv[1] ?? '') === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (invokedAsEntry()) {
  process.stderr.write(\`${ID} solver ready (protocol \${PROTOCOL_VERSION})\\n\`);
  const session = createSession();
  const input = createInterface({ input: process.stdin });
  input.on('line', (line) => {
    const text = line.trim();
    if (text === '') return;
    let message;
    try {
      message = JSON.parse(text);
    } catch (error) {
      process.stdout.write(\`\${JSON.stringify({ v: PROTOCOL_VERSION, id: 0, ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: \`not JSON: \${String(error?.message ?? error)}\` } })}\\n\`);
      return;
    }
    const reply = message?.v !== PROTOCOL_VERSION
      ? { v: PROTOCOL_VERSION, id: message?.id ?? 0, ok: false, error: { code: 'SIMUFORGE_SOLVER_MISSING', message: \`unsupported protocol version \${JSON.stringify(message?.v ?? null)}\` } }
      : { v: PROTOCOL_VERSION, id: message.id, ...session.handle(message.op, message.payload) };
    process.stdout.write(\`\${JSON.stringify(reply)}\\n\`);
  });
}
`;

const readme = [
  `# ${NAME} (${ID})`,
  '',
  '由 scripts/scaffold.mjs 生成。四项纪律（顺序不要颠倒）：',
  '',
  '1. 先打通契约：scripts/probe-metrics.mjs --domain domain.json --run <runs/...>，',
  '   再 scripts/verify-determinism.mjs --solver solver.mjs。',
  '2. 再写真物理：替换 solver.mjs 里的 advance() 与 metrics()；',
  '   不要改指标名（领域契约与门禁都按名字取值）。',
  '3. 守恒必须是逐帧指标：能量残差 由求解器上报，不是事后算一次。',
  '4. 单工况不算证据：登记后用 simuforge_batch 跑 ≥2 个互异工况再判门禁。',
  '',
  '下一步：simuforge_solver_register（zone=draft）→ simuforge_run → simuforge_gate。',
  '',
].join('\n');


writeFileSync(join(OUT, 'domain.json'), `${JSON.stringify(domain, null, 2)}\n`, 'utf8');
writeFileSync(join(OUT, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');
writeFileSync(join(OUT, 'gate-criteria.json'), `${JSON.stringify(criteria, null, 2)}\n`, 'utf8');
writeFileSync(join(OUT, 'solver.mjs'), solver, 'utf8');
writeFileSync(join(OUT, 'README.md'), readme, 'utf8');

console.log(`scaffolded domain "${ID}" (${NAME}) into ${OUT}`);
for (const file of ['domain.json', 'manifest.json', 'gate-criteria.json', 'solver.mjs', 'README.md']) console.log(`  - ${file}`);
console.log('\nnext:');
console.log(`  node scripts/verify-determinism.mjs --solver "${join(OUT, 'solver.mjs')}" --ticks 10`);
console.log(`  node scripts/probe-metrics.mjs --domain "${join(OUT, 'domain.json')}" --run <runs/<runId>>`);
