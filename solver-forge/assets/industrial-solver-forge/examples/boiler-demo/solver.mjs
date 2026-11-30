#!/usr/bin/env node
/**
 * boiler-demo solver — a lumped-capacitance boiler chain (furnace → convection bank → drum).
 *
 * Protocol: stdio-json-lines v1 (see references/05-solver-protocol.md)
 *   host → solver  { v:"v1", id, op, payload }
 *   solver → host  { v:"v1", id, ok:true,  payload }
 *                  { v:"v1", id, ok:false, error:{ code, message } }
 *
 * Five ops: init / step / checkpoint / restore / finalize. stdout carries frames only;
 * every human-readable line goes to stderr.
 *
 * THE MODEL (L1 white box — deliberately the zero-order baseline):
 *
 *     Q_fuel  = mFuel * LHV                                  [MW]
 *     Q_12    = UA12 * (T1 - T2)                             [MW]
 *     Q_23    = UA23 * (T2 - T3)                             [MW]
 *     Q_loss  = UAloss * (T1 - Tamb)                         [MW]   flue + wall loss
 *     Q_steam = mFeed * rLatent                              [MW]   drum draw-off, only if T3 >= Tsat
 *
 *     C1 dT1/dt = Q_fuel - Q_12 - Q_loss
 *     C2 dT2/dt = Q_12   - Q_23
 *     C3 dT3/dt = Q_23   - Q_steam
 *
 * CONSERVATION (this is what gate S5 reads):
 *
 *     seedEnergy   = Σ (Q_fuel - Q_steam - Q_loss) * h        accumulated over sub-steps
 *     storedEnergy = Σ C_i * (T_i - T_i0)
 *     能量残差      = |seedEnergy - storedEnergy| / max(|seedEnergy|, eps)
 *
 *     NOTE: the two sums are accumulated in the SAME discretisation (same sub-step),
 *     so the residual measures the integrator + bookkeeping, not two different
 *     quadratures. A residual that only ever grows with a finer grid means the
 *     equations themselves disagree with the law, not that the number is noisy.
 *
 * SUB-STEPPING (the 5% rule):
 *
 *     tau_min = min(C_i / Σ_j UA_ij)                       [s]
 *     ceiling = 0.05 * tau_min                             [s]
 *     n       = max(1, ceil(dt / ceiling))
 *
 * Determinism: no wall clock, no RNG, fixed summation order, IEEE doubles only.
 * Running the same spec twice must produce bit-identical metrics.
 *
 * UNITS: temperatures degC (differentials only, so no offset problem), energies MW·s,
 * capacities MJ/K, UA MW/K, LHV MJ/kg, rLatent MJ/kg.
 */

import { createInterface } from 'node:readline';
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const PROTOCOL_VERSION = 'v1';
export const KNOWN_OPS = Object.freeze(['init', 'step', 'checkpoint', 'restore', 'finalize']);

/** 5% of the fastest relaxation time — the assumed step ceiling. */
export const CEILING_FRACTION = 0.05;

/** Default plant: a mid-size industrial boiler at design load. */
export const DEFAULT_SPEC = Object.freeze({
  mFuel: 8.0,        // kg/s
  LHV: 22.0,         // MJ/kg
  mFeed: 60.0,       // kg/s
  Tfeed: 105,        // degC
  Tamb: 20,          // degC
  Tsat: 280,         // degC  drum saturation temperature at design pressure
  rLatent: 1.6,      // MJ/kg effective (feedwater heating + latent), deliberately lumped
  C1: 6.0,           // MJ/K  furnace (refractory + gas volume)
  C2: 9.0,           // MJ/K  convection bank
  C3: 30.0,          // MJ/K  drum + water inventory
  UA12: 0.21,        // MW/K
  UA23: 0.15,        // MW/K
  UAloss: 0.06,      // MW/K
  T1: 1350,
  T2: 900,
  T3: 275,
});

const NUMERIC_FIELDS = [
  'mFuel', 'LHV', 'mFeed', 'Tfeed', 'Tamb', 'Tsat', 'rLatent',
  'C1', 'C2', 'C3', 'UA12', 'UA23', 'UAloss', 'T1', 'T2', 'T3',
];

/** The simulated plant. A present-but-unusable spec is an error, never a silent default. */
export class Boiler {
  constructor(spec) {
    for (const key of NUMERIC_FIELDS) {
      const value = Number(spec?.[key]);
      if (!Number.isFinite(value)) throw new TypeError(`spec.${key} must be a finite number`);
      this[key] = value;
    }
    if (this.C1 <= 0 || this.C2 <= 0 || this.C3 <= 0) throw new RangeError('C1..C3 must be positive');
    if (this.UA12 < 0 || this.UA23 < 0 || this.UAloss < 0) throw new RangeError('UA values must be non-negative');
    if (this.LHV <= 0) throw new RangeError('LHV must be positive');
    this.time = 0;
    this.steps = 0;
    this.substeps = 0;
    this.seedEnergy = 0;
    this.T1_0 = this.T1;
    this.T2_0 = this.T2;
    this.T3_0 = this.T3;
    this._residual = 0;
  }

  /** Fuel thermal power, MW. */
  get qFuel() {
    return this.mFuel * this.LHV;
  }

  /**
   * Heat actually drawn off as steam, MW.
   * Zero below BOTH the saturation temperature and the feedwater temperature: a drum
   * colder than its feed cannot boil anything, and pretending otherwise would make the
   * model produce steam from a cold start (a classic "looks fine, physically absurd" bug).
   */
  get qSteam() {
    const boiling = this.T3 >= Math.max(this.Tsat, this.Tfeed);
    return boiling ? this.mFeed * this.rLatent : 0;
  }

  /** Flue + wall loss, MW. */
  get qLoss() {
    return this.UAloss * (this.T1 - this.Tamb);
  }

  /** Fastest relaxation time of the chain, seconds. */
  tauMin() {
    const row1 = this.UA12 + this.UAloss;
    const row2 = this.UA12 + this.UA23;
    const row3 = this.UA23;
    const candidates = [
      row1 > 0 ? this.C1 / row1 : Infinity,
      row2 > 0 ? this.C2 / row2 : Infinity,
      row3 > 0 ? this.C3 / row3 : Infinity,
    ];
    return Math.min(...candidates);
  }

  /** The assumed step ceiling, seconds. */
  assumedStepCeiling() {
    const tau = this.tauMin();
    return Number.isFinite(tau) && tau > 0 ? CEILING_FRACTION * tau : 1;
  }

  /**
   * Advance `dt` seconds with equal sub-steps, accumulating the conservation books
   * in the same discretisation as the state update.
   * @param dt - seconds, must be positive and finite.
   */
  advance(dt) {
    const ceiling = this.assumedStepCeiling();
    const count = Math.max(1, Math.ceil(dt / ceiling));
    const h = dt / count;
    for (let index = 0; index < count; index += 1) {
      // Evaluate every flux at the SUB-STEP START state, then apply — explicit Euler,
      // fixed order of operations, so the arithmetic is reproducible bit for bit.
      const qFuel = this.qFuel;
      const qLoss = this.qLoss;
      const qSteam = this.qSteam;
      const q12 = this.UA12 * (this.T1 - this.T2);
      const q23 = this.UA23 * (this.T2 - this.T3);

      this.T1 += ((qFuel - q12 - qLoss) / this.C1) * h;
      this.T2 += ((q12 - q23) / this.C2) * h;
      this.T3 += ((q23 - qSteam) / this.C3) * h;

      this.seedEnergy += (qFuel - qSteam - qLoss) * h;
    }
    this.time += dt;
    this.steps += 1;
    this.substeps += count;

    const stored = this.C1 * (this.T1 - this.T1_0)
      + this.C2 * (this.T2 - this.T2_0)
      + this.C3 * (this.T3 - this.T3_0);
    const scale = Math.max(Math.abs(this.seedEnergy), 1e-9);
    this._residual = Math.abs(this.seedEnergy - stored) / scale;
  }

  /** The metrics the panel binds to. Names MUST equal domain.json variable names. */
  metrics() {
    return {
      'T.furnace': this.T1,
      'T.convection': this.T2,
      'T.drum': this.T3,
      '热负荷': this.qSteam,
      '燃料热功率': this.qFuel,
      '能量残差': this._residual,
      '最大温度': Math.max(this.T1, this.T2, this.T3),
      '子步数': this.substeps,
    };
  }

  /** Validate that every reported metric is finite before it leaves the process. */
  assertFinite(metrics) {
    for (const [key, value] of Object.entries(metrics)) {
      if (!Number.isFinite(value)) throw new RangeError(`metric ${key} is not finite: ${String(value)}`);
    }
  }
}

/** The handshake half of the export contract. */
export function handshake() {
  return { v: PROTOCOL_VERSION, protocolVersion: PROTOCOL_VERSION, ops: [...KNOWN_OPS] };
}

/** Build one solver session. Exported for selftests; the stdio loop calls it too. */
export function createSession() {
  const state = { boiler: null, solverRef: null, seed: null, networkSource: null };

  function init(payload) {
    const solverRef = payload?.solverRef;
    if (typeof solverRef !== 'string' || solverRef === '') {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'init requires solverRef' } };
    }
    const supplied = payload?.network ?? payload?.spec;
    let boiler;
    if (supplied === undefined || supplied === null || typeof supplied !== 'object') {
      return {
        ok: false,
        error: {
          code: 'SIMUFORGE_SPEC_INVALID',
          message: 'init requires a spec object; this solver has no silent default plant',
        },
      };
    }
    try {
      boiler = new Boiler(supplied);
    } catch (error) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: `the boiler spec is unusable: ${String(error?.message ?? error)}` } };
    }
    state.boiler = boiler;
    state.solverRef = solverRef;
    state.seed = payload?.seed ?? null;
    // Every plant this solver runs comes from the caller's spec; there is no built-in
    // network to fall back to, so the honest answer is always 'supplied'.
    state.networkSource = 'supplied';
    const metrics = boiler.metrics();
    return {
      ok: true,
      payload: {
        solverRef,
        dt: 1,
        nodes: ['furnace', 'convection', 'drum'],
        metrics: Object.keys(metrics),
        networkSource: state.networkSource,
        stableStep: boiler.assumedStepCeiling(),
        fuelPower: boiler.qFuel,
      },
    };
  }

  function step(payload) {
    if (state.boiler === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'step before init' } };
    const t = payload?.t;
    if (typeof t !== 'number' || !Number.isFinite(t)) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'step requires a numeric t' } };
    }
    const dt = payload?.dt ?? 1;
    if (typeof dt !== 'number' || !Number.isFinite(dt) || dt <= 0) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'dt must be a positive number' } };
    }
    state.boiler.advance(dt);
    const metrics = state.boiler.metrics();
    try {
      state.boiler.assertFinite(metrics);
    } catch (error) {
      return { ok: false, error: { code: 'SIMUFORGE_NUMERIC', message: String(error?.message ?? error) } };
    }
    return { ok: true, payload: { t: state.boiler.time, metrics } };
  }

  function checkpoint() {
    if (state.boiler === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'checkpoint before init' } };
    const b = state.boiler;
    return {
      ok: true,
      payload: {
        checkpoint: {
          solverRef: state.solverRef,
          seed: state.seed,
          step: b.steps,
          time: b.time,
          substeps: b.substeps,
          temperatures: [b.T1, b.T2, b.T3],
          initialTemperatures: [b.T1_0, b.T2_0, b.T3_0],
          seedEnergy: b.seedEnergy,
          spec: {
            mFuel: b.mFuel, LHV: b.LHV, mFeed: b.mFeed, Tfeed: b.Tfeed, Tamb: b.Tamb,
            Tsat: b.Tsat, rLatent: b.rLatent, C1: b.C1, C2: b.C2, C3: b.C3,
            UA12: b.UA12, UA23: b.UA23, UAloss: b.UAloss,
          },
        },
      },
    };
  }

  function restore(payload) {
    if (state.boiler === null) return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'restore before init' } };
    const checkpoint = payload?.checkpoint;
    if (checkpoint === null || typeof checkpoint !== 'object') {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'restore requires a checkpoint object' } };
    }
    const temps = checkpoint.temperatures;
    if (!Array.isArray(temps) || temps.length !== 3 || !temps.every(Number.isFinite)) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'the checkpoint does not match this boiler (temperatures[3])' } };
    }
    if (checkpoint.solverRef !== state.solverRef) {
      return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: 'the checkpoint belongs to another solverRef' } };
    }
    const b = state.boiler;
    b.T1 = temps[0];
    b.T2 = temps[1];
    b.T3 = temps[2];
    const initial = checkpoint.initialTemperatures;
    if (Array.isArray(initial) && initial.length === 3) {
      b.T1_0 = initial[0];
      b.T2_0 = initial[1];
      b.T3_0 = initial[2];
    }
    b.time = Number(checkpoint.time ?? 0);
    b.steps = Number(checkpoint.step ?? 0);
    b.substeps = Number(checkpoint.substeps ?? 0);
    b.seedEnergy = Number(checkpoint.seedEnergy ?? 0);
    return { ok: true, payload: { t: b.time } };
  }

  function finalize() {
    if (state.boiler === null) return { ok: true, payload: { steps: 0, simulatedSec: 0 } };
    const b = state.boiler;
    return { ok: true, payload: { steps: b.steps, simulatedSec: b.time, metrics: b.metrics() } };
  }

  const handlers = { init, step, checkpoint, restore, finalize };
  return {
    init, step, checkpoint, restore, finalize,
    handle(operation, payload) {
      const handler = handlers[operation];
      if (handler === undefined) {
        return { ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: `unknown op: ${String(operation)}` } };
      }
      return handler(payload);
    },
  };
}

/** Only run the stdio loop when THIS file is the entry, never on import. */
function invokedAsEntry() {
  try {
    return realpathSync(process.argv[1] ?? '') === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (invokedAsEntry()) {
  process.stderr.write(`boiler-demo solver ready (protocol ${PROTOCOL_VERSION})\n`);
  const session = createSession();
  const input = createInterface({ input: process.stdin });
  input.on('line', (line) => {
    const text = line.trim();
    if (text === '') return;
    let message;
    try {
      message = JSON.parse(text);
    } catch (error) {
      // id 0 is the honest answer: which call this was is unknowable, and inventing
      // an id would answer a live caller with someone else's payload.
      process.stdout.write(`${JSON.stringify({ v: PROTOCOL_VERSION, id: 0, ok: false, error: { code: 'SIMUFORGE_SPEC_INVALID', message: `not JSON: ${String(error?.message ?? error)}` } })}\n`);
      return;
    }
    let reply;
    if (message?.v !== PROTOCOL_VERSION) {
      reply = { v: PROTOCOL_VERSION, id: message?.id ?? 0, ok: false, error: { code: 'SIMUFORGE_SOLVER_MISSING', message: `unsupported protocol version ${JSON.stringify(message?.v ?? null)}` } };
    } else {
      reply = { v: PROTOCOL_VERSION, id: message.id, ...session.handle(message.op, message.payload) };
    }
    process.stdout.write(`${JSON.stringify(reply)}\n`);
  });
}
