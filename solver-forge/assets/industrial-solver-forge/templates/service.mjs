#!/usr/bin/env node
/**
 * service.mjs -- single-port observation service skeleton.
 *
 * node built-in http only. Zero dependencies. NO DOMAIN COMPUTATION.
 *
 * Endpoints (one job each; deleting any of them must not change the others):
 *   GET  /                minimal operator page (no domain words, no numbers)
 *   GET  /api/health      liveness + honest status: { ok, status, ... }
 *   GET  /api/state       the current frame, exactly as read (never recomputed)
 *   GET  /api/stream      SSE: `hello` first, then { type:'frame', frame } envelopes
 *   GET  /api/audit       the last N audit records (in-memory mirror)
 *   POST /api/audit       append ONE record to ./audit/<YYYY-MM>.jsonl (append-only)
 *
 * Layer boundary (references/08-simulation-system.md section 2):
 *   This file may assemble frames, keep a ring buffer, push and write audit.
 *   It must NOT clamp, smooth, impute or otherwise "fix" a metric. A line like
 *   `if (metric > x) metric = x` here is a layer violation: the number shown
 *   would stop being the number the engine produced.
 *
 * Frame source, exactly one of:
 *   * an injected `getFrame()` callable (pass it to createService), or
 *   * a single `frame.json` file (--frame <path> / FRAME_PATH / ./frame.json).
 *   Missing or unreadable input becomes an explicit degraded entry -- never 0,
 *   never a default value (references/08 section 3.3).
 *
 * Determinism note: the audit log uses WALL-CLOCK time (who did what, when).
 * Frames must carry SIMULATION time (`t`) -- never derive `t` from the clock.
 *
 * usage:
 *   node templates/service.mjs [--port 8787] [--frame ./frame.json] [--audit ./audit]
 */

import { createServer } from 'node:http';
import { appendFileSync, existsSync, mkdirSync, readFileSync, realpathSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const SERVICE_NAME = 'simdex-service-skeleton';
export const PROTOCOL_HINT = 'see references/08-simulation-system.md';
export const RING_SIZE = 3000;
export const AUDIT_KEEP = 200;
export const MAX_BODY_BYTES = 64 * 1024;

/**
 * Product identity — see references/16-naming-and-branding.md.
 *
 * Every simulation / decision system built on this skeleton is a SimDex system:
 *
 *     SimDex：Simulation & Intelligent Model-based Decision EXecution <sep> <系统名称>
 *
 * `separator` is the ONLY place to change if an organisation mandates a literal
 * "+" instead of "·": one constant, one change, and the page title, header, about
 * block and audit records all follow.
 */
export const BRAND = Object.freeze({
  short: 'SimDex',
  full: 'Simulation & Intelligent Model-based Decision EXecution',
  separator: '·',
});

/** The system's own name, e.g. "锅炉燃烧决策支持系统". Never hard-code it per page. */
export const SYSTEM_NAME = process.env.SIMDEX_SYSTEM_NAME ?? '<系统名称>';

/** The canonical long name: `SimDex：Simulation & … EXecution · <系统名称>`. */
export const BRAND_TITLE = `${BRAND.short}：${BRAND.full} ${BRAND.separator} ${SYSTEM_NAME}`;

/** The short name used in page titles, tabs and audit `ref` fields. */
export const BRAND_SHORT_TITLE = `${BRAND.short} ${BRAND.separator} ${SYSTEM_NAME}`;

/** File name of the mandated logo, served at `/simdex-logo.jpg`. */
export const LOGO_FILE = 'simdex-logo.jpg';

export const MAX_FRAME_BYTES = 1024 * 1024;

/** The frame fields this service expects. Missing ones are reported, never filled. */
export const REQUIRED_FRAME_FIELDS = Object.freeze([
  't', 'index', 'inputs', 'meas', 'metrics', 'decisions', 'predictions', 'meta',
]);

function asText(error) {
  return String(error && error.message ? error.message : error);
}

function monthStamp(date) {
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`;
}

/**
 * Build the service object. Pure wiring: pass `getFrame` in tests, a file path in
 * production. Nothing here knows what the numbers mean.
 */
export function createService(options = {}) {
  const {
    getFrame = null,
    framePath = resolve(process.env.FRAME_PATH || 'frame.json'),
    auditDir = resolve(process.env.AUDIT_DIR || 'audit'),
    ringSize = RING_SIZE,
    now = () => new Date(),
  } = options;

  const ring = [];
  const audit = [];
  const subscribers = new Set();
  const startedAt = Date.now();
  let lastFrameAt = null;
  let lastDegraded = [];
  let lastSource = typeof getFrame === 'function' ? 'injected' : 'file';

  /** Read the current frame. Structural checks only -- this file never computes. */
  function readFrame() {
    lastSource = typeof getFrame === 'function' ? 'injected' : 'file';
    if (typeof getFrame === 'function') {
      try {
        const frame = getFrame();
        return finish(frame, 'injected', []);
      } catch (error) {
        return degraded(null, 'injected', 'FRAME_SOURCE_FAILED', asText(error));
      }
    }
    if (!existsSync(framePath)) {
      return degraded(null, 'file', 'FRAME_MISSING', framePath);
    }
    let raw;
    try {
      raw = readFileSync(framePath, 'utf8');
    } catch (error) {
      return degraded(null, 'file', 'FRAME_UNREADABLE', asText(error));
    }
    if (Buffer.byteLength(raw, 'utf8') > MAX_FRAME_BYTES) {
      return degraded(null, 'file', 'FRAME_TOO_LARGE', `>${MAX_FRAME_BYTES} bytes`);
    }
    let frame;
    try {
      frame = JSON.parse(raw);
    } catch (error) {
      return degraded(null, 'file', 'FRAME_NOT_JSON', asText(error));
    }
    const missing = [];
    if (frame === null || typeof frame !== 'object' || Array.isArray(frame)) {
      return degraded(null, 'file', 'FRAME_NOT_OBJECT', 'frame.json must hold one object');
    }
    for (const field of REQUIRED_FRAME_FIELDS) {
      if (!(field in frame)) missing.push(field);
    }
    const problems = missing.map((field) => ({ code: 'FRAME_FIELD_MISSING', field }));
    return finish(frame, 'file', problems);
  }

  function degraded(frame, source, code, detail) {
    const problems = [{ code, detail }];
    lastSource = source;
    lastDegraded = problems;
    process.stderr.write(`[degraded] ${code}: ${detail}\n`);
    return { frame, source, degraded: problems };
  }

  function finish(frame, source, problems) {
    lastFrameAt = now().toISOString();
    lastDegraded = problems;
    for (const problem of problems) {
      process.stderr.write(`[degraded] ${problem.code} ${problem.field || problem.detail || ''}\n`);
    }
    pushFrame(frame);
    return { frame, source, degraded: problems };
  }

  /** Ring buffer of the most recent frames: the ring is what "回看" reads, not a re-run. */
  function pushFrame(frame) {
    if (frame === null || typeof frame !== 'object') return;
    const index = Number.isFinite(frame.index) ? frame.index : null;
    const tail = ring.length > 0 ? ring[ring.length - 1] : null;
    if (index !== null && tail && tail.index === index) {
      ring[ring.length - 1] = frame;
      return;
    }
    ring.push(frame);
    while (ring.length > ringSize) ring.shift();
  }

  /**
   * Append one audit record. Append-only: never rewrite a line, never delete one.
   * Undo is a NEW record, not a removed one (references/08 section 11).
   */
  function appendAudit(record) {
    const at = now();
    const entry = {
      at: at.toISOString(),
      action: String((record && record.action) || 'unknown'),
      actor: String((record && record.actor) || 'unknown'),
      ref: (record && record.ref) || null,
      detail: (record && record.detail) || null,
    };
    try {
      mkdirSync(auditDir, { recursive: true });
      appendFileSync(join(auditDir, `${monthStamp(at)}.jsonl`), `${JSON.stringify(entry)}\n`, 'utf8');
    } catch (error) {
      // An unwritable audit log is a degraded state, not a silent success.
      process.stderr.write(`[degraded] AUDIT_WRITE_FAILED: ${asText(error)}\n`);
      entry.writeError = asText(error);
    }
    audit.push(entry);
    while (audit.length > AUDIT_KEEP) audit.shift();
    return entry;
  }

  function snapshot() {
    const read = readFrame();
    return {
      ...read,
      buffered: ring.length,
      lastIndex: ring.length > 0 ? ring[ring.length - 1].index ?? null : null,
      lastFrameAt,
    };
  }

  function sendJson(res, statusCode, body) {
    const text = JSON.stringify(body);
    res.writeHead(statusCode, {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
      'content-length': Buffer.byteLength(text, 'utf8'),
    });
    res.end(text);
  }

  function handleState(req, res) {
    sendJson(res, 200, { ok: true, ...snapshot(), service: SERVICE_NAME });
  }

  function handleHealth(req, res) {
    // Probe the source on every health call: `ok:true` means "the service is alive",
    // `frame.degraded` says whether the frame itself is usable. Never let a broken
    // frame hide behind a green health check.
    const read = readFrame();
    sendJson(res, 200, {
      ok: true,
      status: 'ok',
      service: SERVICE_NAME,
      protocolHint: PROTOCOL_HINT,
      uptimeSec: Math.round((Date.now() - startedAt) / 1000),
      frame: {
        source: read.source,
        lastFrameAt,
        buffered: ring.length,
        degraded: read.degraded,
      },
      subscribers: subscribers.size,
      auditDir,
    });
  }

  function handleStream(req, res) {
    res.writeHead(200, {
      'content-type': 'text/event-stream; charset=utf-8',
      'cache-control': 'no-store',
      connection: 'keep-alive',
      'x-accel-buffering': 'no',
    });
    // The envelope is mandatory: a client that reads `parsed` instead of
    // `parsed.frame` sees an empty frame and every panel stays blank.
    res.write(`data: ${JSON.stringify({ type: 'hello', service: SERVICE_NAME, at: now().toISOString() })}\n\n`);
    subscribers.add(res);
    const drop = () => {
      subscribers.delete(res);
      try {
        res.end();
      } catch {
        /* already gone */
      }
    };
    req.on('close', drop);
    req.on('error', drop);
  }

  function broadcast(type, payload) {
    const line = `data: ${JSON.stringify({ type, ...payload })}\n\n`;
    for (const res of [...subscribers]) {
      try {
        res.write(line);
      } catch {
        subscribers.delete(res);
      }
    }
  }

  function handleAuditGet(req, res) {
    sendJson(res, 200, { ok: true, keep: AUDIT_KEEP, records: audit.slice() });
  }

  function handleAuditPost(req, res) {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        sendJson(res, 413, { ok: false, error: { code: 'BODY_TOO_LARGE', limit: MAX_BODY_BYTES } });
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (size > MAX_BODY_BYTES) return;
      let record;
      try {
        record = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
      } catch (error) {
        sendJson(res, 400, { ok: false, error: { code: 'AUDIT_NOT_JSON', detail: asText(error) } });
        return;
      }
      if (record === null || typeof record !== 'object' || Array.isArray(record)) {
        sendJson(res, 400, { ok: false, error: { code: 'AUDIT_NOT_OBJECT' } });
        return;
      }
      if (!record.action) {
        sendJson(res, 400, { ok: false, error: { code: 'AUDIT_ACTION_REQUIRED' } });
        return;
      }
      sendJson(res, 201, { ok: true, record: appendAudit(record) });
    });
  }

  function handlePage(req, res) {
    const html = `<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>${BRAND_SHORT_TITLE}</title>
<link rel="icon" type="image/jpeg" href="/${LOGO_FILE}">
<style>
:root{color-scheme:dark}body{margin:0;font:14px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;
background:#0f1115;color:#d7dbe0}header{padding:12px 16px;border-bottom:1px solid #242a33;display:flex;align-items:center;gap:10px}
header img{height:28px;width:auto;border-radius:4px;background:#fff;padding:2px}
header .name{font-family:ui-sans-serif,system-ui,sans-serif;letter-spacing:.01em}
header .name b{font-weight:600}
main{padding:16px;display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
section{border:1px solid #242a33;border-radius:8px;padding:12px}
h2{margin:0 0 8px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#8b95a1}
pre{margin:0;white-space:pre-wrap;word-break:break-all;max-height:40vh;overflow:auto}
</style></head><body>
<header>
<img src="/${LOGO_FILE}" alt="SimDex" height="28" onerror="this.replaceWith(Object.assign(document.createElement('span'),{textContent:'[logo missing: put ${LOGO_FILE} beside service.mjs]',style:'color:#e0b34a'}))">
<span class="name"><b>${BRAND.short}</b>：${BRAND.full} ${BRAND.separator} ${SYSTEM_NAME}</span>
<span id="status">connecting</span>
<span style="color:#8b95a1">本页不含领域计算，只显示服务与帧的搬运结果</span>
</header>
<main>
<section><h2>health</h2><pre id="health">-</pre></section>
<section><h2>state</h2><pre id="state">（尚未收到帧：这不是 0，是空）</pre></section>
</main>
<script>
const health = document.getElementById('health');
const state = document.getElementById('state');
const status = document.getElementById('status');
async function pull() {
  try {
    const h = await fetch('/api/health', { cache: 'no-store' });
    health.textContent = JSON.stringify(await h.json(), null, 1);
    status.textContent = 'healthy';
  } catch (error) { status.textContent = 'health unknown: ' + error.message; }
}
pull(); setInterval(pull, 2000);
const es = new EventSource('/api/stream');
es.onmessage = (event) => {
  const parsed = JSON.parse(event.data);
  if (parsed.type === 'frame') state.textContent = JSON.stringify(parsed.frame, null, 1);
  if (parsed.type === 'hello') status.textContent = 'stream connected';
};
es.onerror = () => { status.textContent = 'stream dropped (retrying)'; };
</script></body></html>`;
    res.writeHead(200, {
      'content-type': 'text/html; charset=utf-8',
      'cache-control': 'no-store',
      'content-length': Buffer.byteLength(html, 'utf8'),
    });
    res.end(html);
  }

  /**
   * Serve the mandated logo. It is a real file, not an inlined base64 blob, so the
   * brand can be updated without touching code:
   *   look beside service.mjs first, then the working directory.
   * A missing logo is disclosed in the page header, never silently replaced by a
   * text logotype — an absent brand asset is a packaging bug, not a style choice.
   */
  function handleLogo(req, res) {
    const here = dirname(fileURLToPath(import.meta.url));
    const candidates = [join(here, LOGO_FILE), resolve(LOGO_FILE)];
    const found = candidates.find((candidate) => existsSync(candidate));
    if (found === undefined) {
      sendJson(res, 404, { ok: false, error: { code: 'LOGO_MISSING', looked: candidates } });
      return;
    }
    const bytes = readFileSync(found);
    res.writeHead(200, {
      'content-type': 'image/jpeg',
      'cache-control': 'public, max-age=3600',
      'content-length': bytes.length,
    });
    res.end(bytes);
  }

  function handle(req, res) {
    let url;
    try {
      url = new URL(req.url || '/', 'http://localhost');
    } catch {
      sendJson(res, 400, { ok: false, error: { code: 'BAD_URL' } });
      return;
    }
    const route = `${req.method} ${url.pathname}`;
    switch (route) {
      case 'GET /':
        handlePage(req, res);
        return;
      case `GET /${LOGO_FILE}`:
        handleLogo(req, res);
        return;
      case 'GET /api/health':
        handleHealth(req, res);
        return;
      case 'GET /api/state':
        handleState(req, res);
        return;
      case 'GET /api/stream':
        handleStream(req, res);
        return;
      case 'GET /api/audit':
        handleAuditGet(req, res);
        return;
      case 'POST /api/audit':
        handleAuditPost(req, res);
        return;
      default:
        if (url.pathname.startsWith('/api/')) {
          sendJson(res, 404, { ok: false, error: { code: 'NOT_FOUND', route } });
        } else {
          sendJson(res, 404, { ok: false, error: { code: 'NOT_FOUND', route } });
        }
    }
  }

  return {
    handle,
    readFrame,
    appendAudit,
    snapshot,
    broadcast,
    get subscribers() {
      return subscribers.size;
    },
    get ring() {
      return ring;
    },
    get audit() {
      return audit;
    },
    auditDir,
    framePath,
  };
}

/** Wire the service to a real socket. Returns { server, service } so tests can close it. */
export function startService(config = {}) {
  const {
    port = Number(process.env.PORT || 8787),
    host = process.env.HOST || '127.0.0.1',
    tickMs = Number(process.env.TICK_MS || 1000),
    ...options
  } = config;
  if (!Number.isInteger(port) || port < 0 || port > 65535) {
    throw new RangeError(`port must be an integer in 0..65535, got ${JSON.stringify(port)}`);
  }
  const service = createService(options);
  const server = createServer(service.handle);

  // One ticker for all subscribers: N panels must not mean N pollers.
  const timer = setInterval(() => {
    if (service.subscribers === 0) return;
    const { frame } = service.readFrame();
    if (frame) service.broadcast('frame', { frame });
  }, Math.max(50, tickMs));
  timer.unref?.();

  server.on('listening', () => {
    const address = server.address();
    const shown = typeof address === 'object' && address ? address.port : port;
    process.stderr.write(`${SERVICE_NAME} listening on http://${host}:${shown}\n`);
  });
  server.on('error', (error) => {
    process.stderr.write(`[fatal] ${error && error.code ? error.code : 'SERVER_ERROR'}: ${asText(error)}\n`);
    if (error && error.code === 'EADDRINUSE') {
      process.stderr.write(`[next] port ${port} is taken: pass --port <free-port>; do not assume the old process is yours\n`);
    }
    process.exitCode = 1;
  });
  server.listen(port, host);
  service.appendAudit({ action: 'service.start', actor: 'system', ref: SERVICE_NAME, detail: { host, port } });
  return { server, service, stop: () => { clearInterval(timer); server.close(); } };
}

/** Only start a server when THIS file is the entry, never on import. */
function invokedAsEntry() {
  try {
    return realpathSync(process.argv[1] ?? '') === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

function parseArgs(argv) {
  const flags = { port: undefined, frame: undefined, audit: undefined, tickMs: undefined };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    const next = argv[index + 1];
    if (token === '--port' && next) { flags.port = Number(next); index += 1; }
    else if (token === '--frame' && next) { flags.frame = next; index += 1; }
    else if (token === '--audit' && next) { flags.audit = next; index += 1; }
    else if (token === '--tick' && next) { flags.tickMs = Number(next); index += 1; }
    else if (token === '--help' || token === '-h') {
      process.stderr.write('usage: node service.mjs [--port N] [--frame path] [--audit dir] [--tick ms]\n');
      process.exit(0);
    }
  }
  return flags;
}

if (invokedAsEntry()) {
  const flags = parseArgs(process.argv.slice(2));
  startService({
    ...(flags.port !== undefined ? { port: flags.port } : {}),
    ...(flags.tickMs !== undefined ? { tickMs: flags.tickMs } : {}),
    ...(flags.frame !== undefined ? { framePath: resolve(flags.frame) } : {}),
    ...(flags.audit !== undefined ? { auditDir: resolve(flags.audit) } : {}),
  });
}
