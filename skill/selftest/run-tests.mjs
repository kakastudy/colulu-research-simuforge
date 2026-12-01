#!/usr/bin/env node
/**
 * Offline selftest for the industrial-solver-forge bundle.
 *
 * WHAT THIS PROVES
 *   A. the package manifest, the bundle patch and the locale files agree;
 *   B. the skill body is intact: frontmatter shape, declared references all
 *      exist, and every markdown relative link resolves (no dead links);
 *   C. every shipped JSON parses, and the JSON Schemas are parseable objects;
 *   D. the provider registers the shape the registry requires, `list()` stays
 *      cheap, `get()` strips frontmatter, and a corrupted SKILL.md fails loud
 *      instead of vanishing from the catalogue;
 *   E. the shipped demo solver really speaks stdio-json-lines v1: init/step/
 *      finalize answer, metrics are finite, conservation residual is at machine
 *      precision, two identical runs are bit-identical, and `step` before
 *      `init` is refused with SIMUFORGE_SPEC_INVALID;
 *   F. Windows batch files are CRLF (LF-only breaks cmd.exe with exit 255).
 *
 * WHAT THIS DOES NOT PROVE
 *   That the plugin loads inside a real profile. Only the composed profile shows
 *   that: install the bundle and read it back, or install the skill directory and
 *   ask a fresh session for its skill catalogue.
 *
 * Usage: node selftest/run-tests.mjs  [--verbose]
 */

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const ASSETS = join(ROOT, 'assets', 'industrial-solver-forge');
const SKILL_NAME = 'industrial-solver-forge';
const VERBOSE = process.argv.includes('--verbose');

let passed = 0;
const failures = [];
const notes = [];

/** Record one assertion. */
function check(label, fn) {
  try {
    fn();
    passed += 1;
    if (VERBOSE) console.log(`  ok   ${label}`);
  } catch (error) {
    failures.push({ label, message: String(error?.message ?? error) });
    console.log(`  FAIL ${label}\n       ${String(error?.message ?? error)}`);
  }
}

/** Record one assertion whose body is async. */
async function checkAsync(label, fn) {
  try {
    await fn();
    passed += 1;
    if (VERBOSE) console.log(`  ok   ${label}`);
  } catch (error) {
    failures.push({ label, message: String(error?.message ?? error) });
    console.log(`  FAIL ${label}\n       ${String(error?.message ?? error)}`);
  }
}

/** Assert helper: throws with a readable message. */
function assert(condition, message) {
  if (!condition) throw new Error(message);
}

/** Read a UTF-8 file. */
function readText(path) {
  return readFileSync(path, 'utf8');
}

/** Walk a directory tree, returning file paths. */
function walk(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

/** Minimal frontmatter reader (key: value lines only). */
function frontmatter(text) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(text);
  if (match === null) return null;
  const out = {};
  for (const line of match[1].split(/\r?\n/u)) {
    const pair = /^([A-Za-z0-9_-]+):[ \t]*(.*)$/u.exec(line);
    if (pair !== null) out[pair[1]] = pair[2].trim();
  }
  return out;
}

const files = walk(ASSETS);
const rel = (path) => relative(ROOT, path).replace(/\\/gu, '/');

// ─── A. package manifest / patch / locale ────────────────────────────────────
console.log('\nA. package, patch and locale');

const pkg = JSON.parse(readText(join(ROOT, 'package.json')));
check('package.json declares the bundle patch', () => {
  assert(pkg.dsh?.bundle?.patch === './cordis.patch.yml', `dsh.bundle.patch is ${String(pkg.dsh?.bundle?.patch)}`);
  assert(pkg.type === 'module', 'package must be type: module');
  assert(pkg.files.includes('assets'), 'files[] must ship assets/');
});
check('bundle patch inserts exactly one row, named after the package', () => {
  const patch = readText(join(ROOT, 'cordis.patch.yml'));
  const inserts = patch.split(/\r?\n/u).filter((line) => /^\s*-\s*insert:\s*$/u.test(line));
  assert(inserts.length === 1, `expected 1 "insert:" block, found ${inserts.length}`);
  const rowIds = [...patch.matchAll(/^\s*-\s*id:\s*(\S+)\s*$/gmu)].map((m) => m[1]);
  const rowNames = [...patch.matchAll(/^\s*name:\s*(\S+)\s*$/gmu)].map((m) => m[1]);
  assert(rowIds.includes('skill-industrial-solver'), `patch row id missing; ids=${rowIds.join(',')}`);
  assert(rowNames.includes(pkg.name), `patch row name must equal package name ${pkg.name}; names=${rowNames.join(',')}`);
});
check('locale files carry a title and description', () => {
  for (const locale of ['zh', 'en']) {
    const doc = JSON.parse(readText(join(ROOT, 'locale', `${locale}.json`)));
    assert(typeof doc.meta?.title === 'string' && doc.meta.title.length > 0, `${locale}: meta.title missing`);
    assert(typeof doc.meta?.description === 'string' && doc.meta.description.length > 0, `${locale}: meta.description missing`);
  }
});

// ─── B. skill body integrity ─────────────────────────────────────────────────
console.log('\nB. skill body integrity');

const skillLocator = join(ASSETS, 'SKILL.md');
const skillRaw = readText(skillLocator);
check('SKILL.md has no BOM and starts with a bare "---"', () => {
  assert(skillRaw.charCodeAt(0) !== 0xfeff, 'SKILL.md begins with a BOM; the registry will ignore the file');
  assert(skillRaw.startsWith('---\n') || skillRaw.startsWith('---\r\n'), 'SKILL.md must start with "---"');
});
check('SKILL.md frontmatter names the skill and carries description + whenToUse', () => {
  const front = frontmatter(skillRaw);
  assert(front !== null, 'no frontmatter');
  assert(front.name === SKILL_NAME, `name is "${front.name}"`);
  assert(/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(front.name), 'name must match ^[a-z0-9]+(-[a-z0-9]+)*$');
  assert(typeof front.description === 'string' && front.description.length > 0, 'description missing');
  assert(front.description.length <= 500, `description is ${front.description.length} chars; the catalogue truncates at 500`);
  assert(typeof front.whenToUse === 'string' && front.whenToUse.length > 0, 'whenToUse missing (camelCase is the only key that is read)');
  for (const retired of ['modelInvocable', 'userInvocable', 'disableModelInvocation', 'when_to_use']) {
    assert(front[retired] === undefined, `retired/ignored frontmatter key present: ${retired}`);
  }
});
check('every references/NN-*.md file (00..16) is present', () => {
  const missing = [];
  for (let index = 0; index <= 16; index += 1) {
    const prefix = String(index).padStart(2, '0');
    const hit = readdirSync(join(ASSETS, 'references')).filter((f) => f.startsWith(`${prefix}-`) && f.endsWith('.md'));
    if (hit.length !== 1) missing.push(`${prefix} (found ${hit.length})`);
  }
  assert(missing.length === 0, `missing/duplicate reference files: ${missing.join(', ')}`);
});
check('no markdown relative link is dead', () => {
  const dead = [];
  for (const path of files.filter((f) => f.endsWith('.md'))) {
    const text = readText(path);
    for (const match of text.matchAll(/\]\(([^)#\s]+)(?:#[^)]*)?\)/gu)) {
      const target = match[1];
      if (/^(https?:|mailto:)/u.test(target)) continue;
      const resolved = resolve(dirname(path), target);
      try {
        statSync(resolved);
      } catch {
        dead.push(`${rel(path)} -> ${target}`);
      }
    }
  }
  assert(dead.length === 0, `dead links:\n       ${dead.join('\n       ')}`);
});
check('SKILL.md routes to every reference file it ships', () => {
  const referenced = new Set([...skillRaw.matchAll(/references\/([0-9]{2}-[a-z0-9-]+\.md)/gu)].map((m) => m[1]));
  const shipped = new Set(readdirSync(join(ASSETS, 'references')));
  const unmentioned = [...shipped].filter((f) => !referenced.has(f));
  assert(unmentioned.length === 0, `shipped but never routed: ${unmentioned.join(', ')}`);
});

// ─── C. JSON + schemas ───────────────────────────────────────────────────────
console.log('\nC. JSON documents and schemas');

check('every shipped .json parses', () => {
  const bad = [];
  for (const path of files.filter((f) => f.endsWith('.json'))) {
    try {
      JSON.parse(readText(path));
    } catch (error) {
      bad.push(`${rel(path)}: ${error.message}`);
    }
  }
  assert(bad.length === 0, bad.join('; '));
});
check('four schemas exist and are usable draft-07 documents', () => {
  const wanted = ['domain.schema.json', 'solver-manifest.schema.json', 'gate-criteria.schema.json', 'panel-spec.schema.json'];
  for (const name of wanted) {
    const doc = JSON.parse(readText(join(ASSETS, 'schemas', name)));
    assert(typeof doc === 'object' && doc !== null, `${name} is not an object`);
    assert(typeof doc.$schema === 'string' && doc.$schema.includes('draft-07'), `${name} has no draft-07 $schema`);
    assert(
      doc.type === 'object' || doc.type === 'array' || doc.oneOf !== undefined || doc.anyOf !== undefined || doc.$ref !== undefined,
      `${name} declares no root shape (type / oneOf / anyOf / $ref)`,
    );
  }
});
check('demo domain/manifest/gate-criteria satisfy their own schemas (subset check)', () => {
  const demo = join(ASSETS, 'examples', 'boiler-demo');
  const domain = JSON.parse(readText(join(demo, 'domain.json')));
  const domainSchema = JSON.parse(readText(join(ASSETS, 'schemas', 'domain.schema.json')));
  for (const required of domainSchema.required ?? []) {
    assert(domain[required] !== undefined, `demo domain.json is missing required field "${required}"`);
  }
  const manifest = JSON.parse(readText(join(demo, 'manifest.json')));
  const manifestSchema = JSON.parse(readText(join(ASSETS, 'schemas', 'solver-manifest.schema.json')));
  for (const required of manifestSchema.required ?? []) {
    assert(manifest[required] !== undefined, `demo manifest.json is missing required field "${required}"`);
  }
  assert(manifest.protocolVersion === 'v1', 'demo manifest protocolVersion must be v1');
  const ops = new Set(manifest.ops ?? []);
  for (const op of ['init', 'step', 'checkpoint', 'restore', 'finalize']) {
    assert(ops.has(op), `demo manifest ops missing ${op}`);
  }
  const criteria = JSON.parse(readText(join(demo, 'gate-criteria.json')));
  assert(Array.isArray(criteria) && criteria.length > 0, 'demo gate-criteria must be a non-empty array');
  for (const item of criteria) {
    assert(typeof item.id === 'string' && item.id.length > 0, 'criterion without id');
    assert(item.check !== undefined || item.metric !== undefined, `criterion ${item.id} needs check or metric`);
    // `conservation_residual` is the one handler that reads `criterion.metric` to pick
    // WHICH residual to judge; every other check owns its input. So check+metric is legal
    // there and nowhere else (empirically verified: the workbench gate accepted it).
    if (item.check !== undefined && item.metric !== undefined) {
      assert(item.check === 'conservation_residual', `criterion ${item.id} pairs check "${item.check}" with metric; only conservation_residual does that`);
      assert(item.op !== undefined && Number.isFinite(item.value), `criterion ${item.id} needs op + value when it names a metric`);
    }
  }
});
check('demo domain declares only fields the manifest also declares', () => {
  const demo = join(ASSETS, 'examples', 'boiler-demo');
  const domain = JSON.parse(readText(join(demo, 'domain.json')));
  const manifest = JSON.parse(readText(join(demo, 'manifest.json')));
  const manifestMetrics = new Set((manifest.metrics ?? []).map((metric) => metric.name));
  const declared = domain.variables
    .filter((variable) => variable.kind === 'state' || variable.kind === 'output')
    .map((variable) => variable.name);
  const missing = declared.filter((name) => !manifestMetrics.has(name));
  assert(missing.length === 0, `manifest.metrics does not declare: ${missing.join(', ')}`);
});

// ─── D. provider registration shape ──────────────────────────────────────────
console.log('\nD. provider registration');

const plugin = await import(new URL('../lib/index.js', import.meta.url).href);
check('module exports name / inject / apply', () => {
  assert(plugin.name === 'skill-industrial-solver', `plugin name is ${String(plugin.name)}`);
  assert(Array.isArray(plugin.inject) && plugin.inject.includes('skills'), 'inject must include "skills"');
  assert(typeof plugin.apply === 'function', 'apply is not a function');
});
check('apply() registers one provider whose catalogue entry is well formed', () => {
  const registered = [];
  const ctx = { skills: { registerProvider: (factory) => registered.push(factory) } };
  plugin.apply(ctx, {});
  assert(registered.length === 1, `registered ${registered.length} providers`);
  const provider = registered[0]();
  assert(provider.name === 'dsh-skill-industrial-solver', `provider.name is ${provider.name}`);
  assert(typeof provider.list === 'function' && typeof provider.get === 'function', 'provider needs list() and get()');
});
await checkAsync('list() returns exactly one well-formed candidate', async () => {
  const registered = [];
  plugin.apply({ skills: { registerProvider: (factory) => registered.push(factory) } }, {});
  const provider = registered[0]();
  const list = await provider.list();
  assert(Array.isArray(list) && list.length === 1, `list() returned ${Array.isArray(list) ? list.length : typeof list} entries`);
  const candidate = list[0];
  assert(candidate.name === SKILL_NAME, `candidate.name is ${candidate.name}`);
  assert(candidate.provider === provider.name, 'candidate.provider must equal provider.name');
  assert(candidate.invocation?.modelInvocable === true && candidate.invocation?.userInvocable === true, 'invocation flags must both be true');
  assert(candidate.resourceBase?.kind === 'directory', 'resourceBase.kind must be "directory"');
  assert(candidate.resourceBase?.path === ASSETS, `resourceBase.path is ${candidate.resourceBase?.path}`);
  assert(Number.isFinite(candidate.rank), 'candidate.rank must be a number');
  assert(typeof candidate.whenToUse === 'string' && candidate.whenToUse.length > 0, 'candidate.whenToUse missing');
});
check('get() returns the body without frontmatter, rank or locator', async () => {
  const registered = [];
  plugin.apply({ skills: { registerProvider: (factory) => registered.push(factory) } }, {});
  const provider = registered[0]();
  const entry = await provider.get(provider.list()[0], {});
  assert(typeof entry.content === 'string' && entry.content.length > 0, 'content is empty');
  assert(!entry.content.startsWith('---'), 'content still contains frontmatter');
  assert(entry.rank === undefined, 'get() must not propagate rank');
  assert(entry.locator === undefined, 'get() must not propagate locator');
  assert(entry.content.includes('# 工业求解器锻造'), 'content does not look like the skill body');
});
check('a corrupted SKILL.md fails loud instead of vanishing', () => {
  const scratch = mkdtempSync(join(tmpdir(), 'isf-selftest-'));
  try {
    const cases = [
      ['no frontmatter', '# nothing here\n'],
      ['wrong name', '---\nname: some-other-skill\ndescription: x\n---\nbody\n'],
      ['no description', '---\nname: industrial-solver-forge\n---\nbody\n'],
      ['BOM', '\uFEFF---\nname: industrial-solver-forge\ndescription: x\n---\nbody\n'],
      ['retired key', '---\nname: industrial-solver-forge\ndescription: x\nmodelInvocable: true\n---\nbody\n'],
    ];
    for (const [label, content] of cases) {
      writeFileSync(join(scratch, 'SKILL.md'), content, 'utf8');
      let threw = false;
      try {
        plugin.apply({ skills: { registerProvider: () => {} } }, { assetRoot: scratch });
      } catch {
        threw = true;
      }
      assert(threw, `apply() accepted a broken SKILL.md (${label})`);
    }
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
});

// ─── E. demo solver over the real protocol ───────────────────────────────────
console.log('\nE. demo solver speaks stdio-json-lines v1');

const DEMO = join(ASSETS, 'examples', 'boiler-demo', 'solver.mjs');
const DEMO_SPEC = {
  mFuel: 8, LHV: 22, mFeed: 60, Tfeed: 105, Tamb: 20, Tsat: 280, rLatent: 1.6,
  C1: 6, C2: 9, C3: 30, UA12: 0.21, UA23: 0.15, UAloss: 0.06, T1: 1350, T2: 900, T3: 275,
};

/**
 * Drive the demo solver through one scripted session.
 * @param script - array of `{op, payload}` to send in order.
 * @returns every reply, in order.
 */
function driveSolver(script) {
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(process.execPath, [DEMO], { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    const replies = [];
    let buffer = '';
    let stderr = '';
    const timer = setTimeout(() => {
      child.kill();
      rejectPromise(new Error(`solver did not answer within 10s; stderr=${stderr.slice(0, 400)}`));
    }, 10_000);
    child.stderr.on('data', (chunk) => { stderr += String(chunk); });
    child.stdout.on('data', (chunk) => {
      buffer += String(chunk);
      let index = buffer.indexOf('\n');
      while (index >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (line !== '') replies.push(JSON.parse(line));
        index = buffer.indexOf('\n');
      }
      if (replies.length >= script.length && !child.killed) {
        clearTimeout(timer);
        child.kill();
        resolvePromise(replies);
      }
    });
    child.on('error', (error) => { clearTimeout(timer); rejectPromise(error); });
    let id = 0;
    for (const step of script) {
      id += 1;
      child.stdin.write(`${JSON.stringify({ v: 'v1', id, ...step })}\n`);
    }
  });
}

const happyScript = [
  { op: 'init', payload: { solverRef: 'solver:boiler-demo@selftest', spec: DEMO_SPEC, seed: 42 } },
  { op: 'step', payload: { t: 1, dt: 1 } },
  { op: 'step', payload: { t: 2, dt: 1 } },
  { op: 'step', payload: { t: 3, dt: 1 } },
  { op: 'checkpoint', payload: {} },
  { op: 'finalize', payload: {} },
];

const first = await driveSolver(happyScript).catch((error) => ({ error }));
if (Array.isArray(first)) {
  check('init/step/checkpoint/finalize all answer ok:true', () => {
    first.forEach((reply, index) => {
      assert(reply.ok === true, `reply ${index + 1} (${happyScript[index].op}) failed: ${JSON.stringify(reply.error ?? null)}`);
      assert(reply.id === index + 1, `reply ${index + 1} has id ${reply.id}`);
      assert(reply.v === 'v1', `reply ${index + 1} has v=${String(reply.v)}`);
    });
  });
  check('init reports nodes, metrics and a stable step', () => {
    const payload = first[0].payload;
    assert(Array.isArray(payload.nodes) && payload.nodes.length === 3, 'init must report 3 nodes');
    assert(Array.isArray(payload.metrics) && payload.metrics.length >= 6, 'init must report the metric names');
    assert(Number.isFinite(payload.stableStep) && payload.stableStep > 0, 'init must report a positive stableStep');
    assert(payload.networkSource === 'supplied', 'networkSource must be supplied');
  });
  check('every reported metric is finite and conservation stays at machine precision', () => {
    const metrics = first[5].payload.metrics;
    for (const [key, value] of Object.entries(metrics)) {
      assert(Number.isFinite(value), `metric ${key} is not finite: ${String(value)}`);
    }
    assert(metrics['能量残差'] <= 1e-9, `能量残差 is ${metrics['能量残差']}`);
    assert(metrics['燃料热功率'] === 176, `燃料热功率 is ${metrics['燃料热功率']} (expected mFuel*LHV = 176)`);
    assert(metrics['最大温度'] <= 1650, `最大温度 is ${metrics['最大温度']}`);
  });
  check('three-layer names agree: domain variables == solver metrics == manifest metrics', () => {
    const demo = join(ASSETS, 'examples', 'boiler-demo');
    const declared = new Set(
      JSON.parse(readText(join(demo, 'domain.json'))).variables
        .filter((variable) => variable.kind === 'state' || variable.kind === 'output')
        .map((variable) => variable.name),
    );
    const reported = new Set(Object.keys(first[5].payload.metrics));
    const undeclared = [...reported].filter((name) => !declared.has(name));
    const unreported = [...declared].filter((name) => !reported.has(name));
    assert(undeclared.length === 0, `solver reports metrics the domain does not declare: ${undeclared.join(', ')}`);
    assert(unreported.length === 0, `domain declares metrics the solver never reports: ${unreported.join(', ')}`);
  });

  check('checkpoint carries the full resumable state', () => {
    const checkpoint = first[4].payload.checkpoint;
    assert(checkpoint !== null && typeof checkpoint === 'object', 'checkpoint payload missing');
    assert(Array.isArray(checkpoint.temperatures) && checkpoint.temperatures.length === 3, 'temperatures[3] missing');
    assert(Number.isFinite(checkpoint.time) && Number.isFinite(checkpoint.step), 'time/step missing');
    assert(Number.isFinite(checkpoint.seedEnergy), 'seedEnergy missing (conservation books must survive a restore)');
  });
} else {
  failures.push({ label: 'demo solver session', message: String(first.error) });
  console.log(`  FAIL demo solver session\n       ${String(first.error)}`);
}

const second = await driveSolver(happyScript).catch((error) => ({ error }));
if (Array.isArray(first) && Array.isArray(second)) {
  check('two identical runs are bit-identical (determinism)', () => {
    assert(JSON.stringify(first[5].payload.metrics) === JSON.stringify(second[5].payload.metrics), 'metrics differ between two identical runs');
  });
  const half = await driveSolver([
    { op: 'init', payload: { solverRef: 'solver:boiler-demo@selftest', spec: DEMO_SPEC, seed: 42 } },
    { op: 'step', payload: { t: 1, dt: 1 } },
    { op: 'step', payload: { t: 2, dt: 1 } },
    { op: 'checkpoint', payload: {} },
    { op: 'step', payload: { t: 3, dt: 1 } },
  ]).catch((error) => ({ error }));
  await checkAsync('checkpoint → restore → step equals an uninterrupted run', async () => {
    assert(Array.isArray(half), String(half.error));
    const resumed = await driveSolver([
      { op: 'init', payload: { solverRef: 'solver:boiler-demo@selftest', spec: DEMO_SPEC, seed: 42 } },
      { op: 'step', payload: { t: 1, dt: 1 } },
      { op: 'step', payload: { t: 2, dt: 1 } },
      { op: 'restore', payload: { checkpoint: half[3].payload.checkpoint } },
      { op: 'step', payload: { t: 3, dt: 1 } },
    ]);
    const uninterrupted = await driveSolver([
      { op: 'init', payload: { solverRef: 'solver:boiler-demo@selftest', spec: DEMO_SPEC, seed: 42 } },
      { op: 'step', payload: { t: 1, dt: 1 } },
      { op: 'step', payload: { t: 2, dt: 1 } },
      { op: 'step', payload: { t: 3, dt: 1 } },
    ]);
    assert(JSON.stringify(resumed[4].payload.metrics) === JSON.stringify(uninterrupted[3].payload.metrics), 'restored trajectory drifted');
  });
  const illegal = await driveSolver([{ op: 'step', payload: { t: 1, dt: 1 } }]).catch((error) => ({ error }));
  check('step before init is refused with SIMUFORGE_SPEC_INVALID', () => {
    assert(Array.isArray(illegal), String(illegal.error));
    assert(illegal[0].ok === false, 'step before init was accepted');
    assert(illegal[0].error?.code === 'SIMUFORGE_SPEC_INVALID', `code was ${String(illegal[0].error?.code)}`);
  });
  const unknown = await driveSolver([
    { op: 'init', payload: { solverRef: 'solver:boiler-demo@selftest', spec: DEMO_SPEC } },
    { op: 'explode', payload: {} },
  ]).catch((error) => ({ error }));
  check('an unknown op is refused, not silently ignored', () => {
    assert(Array.isArray(unknown), String(unknown.error));
    assert(unknown[1].ok === false && unknown[1].error?.code === 'SIMUFORGE_SPEC_INVALID', 'unknown op was not refused with SPEC_INVALID');
  });
}

// ─── F. Windows line endings ─────────────────────────────────────────────────
console.log('\nF. batch files are CRLF');

check('no .cmd/.bat/.vbs file is LF-only', () => {
  const bad = [];
  for (const path of files.filter((f) => /\.(cmd|bat|vbs)$/iu.test(f))) {
    const bytes = readFileSync(path);
    let crlf = 0;
    let bareLf = 0;
    for (let index = 0; index < bytes.length; index += 1) {
      if (bytes[index] === 0x0a) {
        if (index > 0 && bytes[index - 1] === 0x0d) crlf += 1;
        else bareLf += 1;
      }
    }
    if (bareLf > 0 && crlf === 0) bad.push(`${rel(path)} (bareLF=${bareLf})`);
  }
  assert(bad.length === 0, `LF-only batch files will fail with exit 255: ${bad.join(', ')}`);
});

// ─── G. templates obey the structural rules of the contracts they encode ─────
console.log('\nG. templates obey the workbench rules');

const SLUG = /^[a-z][a-z0-9-]*$/u;
const MODULE_TYPES = new Set(['process-flow', 'node-inspector', 'scenario', 'alarm', 'line', 'gauge', 'table', 'topology', 'heatmap']);

check('templates/domain.json carries the fields the validator requires', () => {
  const domain = JSON.parse(readText(join(ASSETS, 'templates', 'domain.json')));
  const schema = JSON.parse(readText(join(ASSETS, 'schemas', 'domain.schema.json')));
  for (const field of schema.required ?? []) {
    assert(domain[field] !== undefined, `templates/domain.json is missing required field "${field}"`);
  }
  assert(SLUG.test(domain.id), `templates/domain.json id "${domain.id}" violates the slug rule`);
  for (const variable of domain.variables) {
    assert(typeof variable.unit === 'string' && variable.unit.length > 0, `variable ${variable.name} has no unit`);
    assert(['state', 'input', 'output', 'param'].includes(variable.kind), `variable ${variable.name} has kind ${variable.kind}`);
  }
  for (const gate of domain.gates) {
    assert(gate.check !== undefined || gate.metric !== undefined, `gate ${gate.id} needs check or metric`);
  }
});

check('templates/panel.spec.json satisfies Panel Spec v2 rules', () => {
  const spec = JSON.parse(readText(join(ASSETS, 'templates', 'panel.spec.json')));
  assert(spec.specVersion === 2, `specVersion is ${spec.specVersion}`);
  assert(SLUG.test(spec.id), `spec.id "${spec.id}" violates the slug rule (placeholders do not belong in an id)`);
  assert(SLUG.test(spec.domain), `spec.domain "${spec.domain}" violates the slug rule`);
  const declared = new Set();
  for (const module of spec.modules) {
    assert(declared.has(module.id) === false, `module id repeated: ${module.id}`);
    declared.add(module.id);
    assert(MODULE_TYPES.has(module.type), `module ${module.id} has an invented type: ${module.type}`);
    for (const key of Object.keys(module)) {
      assert(['id', 'type', 'title', 'bind', 'options'].includes(key), `module ${module.id} has an unknown field: ${key}`);
    }
    for (const key of Object.keys(module.bind ?? {})) {
      assert(['source', 'fields', 'ref', 'batchId'].includes(key), `module ${module.id} bind has an unknown field: ${key}`);
    }
    if (module.type === 'line') assert(module.options?.windowSec > 0, `line ${module.id} needs options.windowSec > 0`);
    if (module.type === 'scenario') assert(module.bind?.batchId || module.options?.batchId, `scenario ${module.id} needs a batchId`);
    if (module.bind?.fields?.includes('*')) assert(module.type === 'alarm', `only an alarm may bind ["*"] (module ${module.id} is ${module.type})`);
  }
  const layout = spec.layout ?? {};
  const centre = Array.isArray(layout.center) ? layout.center : [layout.center];
  assert(centre.length === 1, `layout.center must hold exactly one module (found ${centre.length})`);
  const centreModule = spec.modules.find((module) => module.id === centre[0]);
  assert(centreModule !== undefined, `layout.center references undeclared module ${centre[0]}`);
  assert(centreModule.type === 'process-flow', `layout.center must be a process-flow (found ${centreModule.type})`);
  assert((layout.left ?? []).length <= 4, `layout.left holds ${layout.left.length} modules; the budget is 4`);
  assert((layout.right ?? []).length <= 6, `layout.right holds ${layout.right.length} modules; the budget is 6`);
  const hung = [...centre, ...(layout.left ?? []), ...(layout.right ?? [])];
  for (const id of hung) assert(declared.has(id), `layout references undeclared module ${id}`);
  assert(new Set(hung).size === hung.length, 'a module is mounted in more than one region');
});

check('templates/plant.json satisfies Plant DSL v1 rules', () => {
  const document = JSON.parse(readText(join(ASSETS, 'templates', 'plant.json')));
  assert(document.dslVersion === 1, `dslVersion is ${document.dslVersion}`);
  const plant = document.plant;
  assert(SLUG.test(plant.id), `plant.id "${plant.id}" violates the slug rule`);
  assert(SLUG.test(plant.domain), `plant.domain "${plant.domain}" violates the slug rule`);
  assert(Array.isArray(plant.units) && plant.units.length > 0, 'plant.units must be non-empty');
  const ports = new Map();
  for (const unit of plant.units) {
    assert(SLUG.test(unit.id), `unit id "${unit.id}" violates the slug rule`);
    assert(/^[a-z][a-z0-9_-]*$/u.test(unit.kind ?? ''), `unit ${unit.id} has kind "${unit.kind}"`);
    assert(typeof unit.name === 'string' && unit.name.length > 0, `unit ${unit.id} has no name`);
    assert(ports.has(unit.id) === false, `unit id repeated: ${unit.id}`);
    ports.set(unit.id, new Set(Object.values(unit.ports ?? {}).flat()));
    for (const value of Object.values(unit.params ?? {})) assert(Number.isFinite(value), `unit ${unit.id} params must be finite numbers`);
  }
  for (const link of plant.links ?? []) {
    for (const end of ['from', 'to']) {
      const [unitId, port] = String(link[end] ?? '').split('.');
      assert(ports.has(unitId), `link ${end} references unknown unit "${unitId}"`);
      assert(ports.get(unitId).has(port), `link ${end} uses an undeclared port: "${link[end]}"`);
    }
  }
  for (const coupling of plant.couplings ?? []) {
    assert(typeof coupling.type === 'string' && coupling.type.length > 0, 'coupling needs a type');
    for (const end of ['from', 'to']) assert(ports.has(coupling[end]), `coupling ${end} references unknown unit "${coupling[end]}"`);
  }
  for (const scenario of plant.scenarios ?? []) {
    assert(SLUG.test(scenario.id), `scenario id "${scenario.id}" violates the slug rule`);
    assert(scenario.overrides !== undefined && Object.keys(scenario.overrides).length > 0, `scenario "${scenario.id}" overrides nothing`);
  }
  for (const value of Object.values(plant.initial ?? {})) assert(Number.isFinite(value), 'plant.initial values must be finite numbers');
});

// ─── H. SimDex naming and brand assets ──────────────────────────────────────
console.log('\nH. SimDex naming and brand assets');

const BRAND_LOGO = Object.freeze({
  bytes: 6186,
  sha256: '56b51037f74b300d6d751796c1c0e53aeb2aac2efc2135b3134da1ea2d24efe4',
});
const EXPANSION = 'Simulation & Intelligent Model-based Decision EXecution';

check('the mandated logo ships byte-identical', () => {
  const path = join(ASSETS, 'templates', 'simdex-logo.jpg');
  const bytes = readFileSync(path);
  assert(bytes.length === BRAND_LOGO.bytes, `simdex-logo.jpg is ${bytes.length} B, expected ${BRAND_LOGO.bytes} B`);
  const digest = createHash('sha256').update(bytes).digest('hex');
  assert(digest === BRAND_LOGO.sha256, `simdex-logo.jpg sha256 is ${digest}, expected ${BRAND_LOGO.sha256}`);
});

check('SKILL.md teaches the naming rule and the expansion', () => {
  assert(skillRaw.includes('SimDex'), 'SKILL.md never mentions SimDex');
  assert(skillRaw.includes(EXPANSION), 'SKILL.md does not carry the expansion string');
  assert(skillRaw.includes('simdex-logo.jpg'), 'SKILL.md does not name the logo file');
  assert(skillRaw.includes('references/16-naming-and-branding.md'), 'SKILL.md does not route to the branding reference');
});

check('templates carry brand constants instead of scattered strings', () => {
  for (const [file, needles] of [
    ['service.mjs', ["short: 'SimDex'", 'BRAND_TITLE', 'LOGO_FILE', "'simdex-logo.jpg'"]],
    ['contract.ts', ["short: 'SimDex'", 'SYSTEM_SLUG', 'SYSTEM_TITLE', 'LOGO_FILE']],
  ]) {
    const body = readText(join(ASSETS, 'templates', file));
    for (const needle of needles) assert(body.includes(needle), `templates/${file} is missing ${needle}`);
    assert(body.includes(EXPANSION), `templates/${file} does not carry the expansion string`);
  }
  const panel = JSON.parse(readText(join(ASSETS, 'templates', 'panel.spec.json')));
  assert(String(panel.title ?? '').includes('SimDex'), `templates/panel.spec.json title is "${panel.title}"`);
  const contract = readText(join(ASSETS, 'templates', 'goal-contract.yaml'));
  assert(contract.includes('SimDex'), 'templates/goal-contract.yaml has no system block');
  const handoff = readText(join(ASSETS, 'templates', 'handoff.md'));
  assert(handoff.includes('SimDex'), 'templates/handoff.md does not mention the short name');
});

check('no shipped CODE uses a forbidden brand spelling', () => {
  // Markdown is excluded on purpose: the branding reference has to quote the wrong
  // spellings in order to forbid them. Code is where a slip actually ships.
  const forbidden = [/(^|[^A-Za-z_])Simdex(?![A-Za-z_])/u, /(^|[^A-Za-z_])SIMDEX(?![A-Za-z_])/u, /(^|[^A-Za-z_])SimDEX(?![A-Za-z_])/u, /SimDex\s+(AI|Pro)\b/u];
  const hits = [];
  const scanned = files.filter((f) => /\.(mjs|js|cjs|ts|html?|json|ya?ml)$/iu.test(f) && !f.endsWith('run-tests.mjs') && !f.endsWith('check-branding.mjs'));
  for (const path of scanned) {
    const body = readText(path);
    forbidden.forEach((pattern, index) => {
      if (pattern.test(body)) hits.push(`${rel(path)}: forbidden spelling #${index + 1}`);
    });
  }
  assert(hits.length === 0, hits.join('; '));
});

// ─── summary ────────────────────────────────────────────────────────────────
console.log('\n── summary ──');
console.log(`  files shipped : ${files.length}`);
console.log(`  assertions    : ${passed} passed, ${failures.length} failed`);
for (const note of notes) console.log(`  note          : ${note}`);
if (failures.length > 0) {
  console.log('\nRESULT: FAIL');
  process.exitCode = 1;
} else {
  console.log('\nRESULT: PASS  (this does NOT prove the plugin loads in a profile — install it and check the catalogue)');
}
