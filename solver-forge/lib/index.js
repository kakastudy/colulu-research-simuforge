/**
 * dsh-skill-industrial-solver — the DSH-facing plugin.
 *
 * A Host-only bundle that installs one agent skill into this profile:
 * `industrial-solver-forge` — "build, validate, ship and iterate industrial
 * solvers and simulation-computing systems, across domains".
 *
 * The registration follows the shipped `dsh-skill-office` /
 * `dsh-skill-domain-solver` shape rather than a hand-rolled catalogue:
 *
 *   - the provider is registered through `ctx.skills.registerProvider`, so it
 *     lands in the layer of the context that mounted the row (host rows land in
 *     the global layer, which every agent scope reads);
 *   - `list()` stays cheap and `get()` reads the body on demand, so an unused
 *     skill costs one summary line in the catalog;
 *   - `resourceBase` points the model at the skill's own base directory, which
 *     is what lets `SKILL.md` reference `references/`, `templates/`,
 *     `schemas/`, `scripts/` and `examples/` by relative path.
 *
 * The skill is a documentation-and-workflow skill: this plugin contributes no
 * tools and no prompt section of its own. Everything the agent does under this
 * skill, it does with the ordinary tool catalog (markedly: the `simuforge_*`
 * tools when the SimuForge workbench is mounted).
 *
 * FAIL-LOUD DISCIPLINE: a frontmatter that does not name `industrial-solver-forge`,
 * a missing description, a missing asset directory, or a BOM-prefixed SKILL.md
 * throws during `apply()`. A provider that throws is warned and skipped, and the
 * skill then *silently disappears* while the mode still looks healthy — that is
 * the most expensive failure mode in this repository, so it must never be turned
 * into an empty catalogue entry.
 *
 * @module dsh-skill-industrial-solver
 */

import { readFileSync, statSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { fileURLToPath } from 'node:url';

/** Cordis plugin identity. */
export const name = 'skill-industrial-solver';

/** The bundle needs the skill registry; it contributes nothing else. */
export const inject = ['skills'];

/** The one skill this bundle installs. Must match the SKILL.md frontmatter. */
const SKILL_NAME = 'industrial-solver-forge';

/** Provider identity; candidate.provider must equal this exactly. */
const PROVIDER = 'dsh-skill-industrial-solver';

/** Where the skill body came from, shown in the catalog summary. */
const SOURCE = 'plugin:dsh-skill-industrial-solver';

/**
 * Precedence rank for a packaged provider's skill. `dsh-skill` exports
 * `BUNDLED_SKILL_RANK = 600`; the value is restated here so this plugin imports
 * no runtime package. Rank only decides same-name duplicates inside one layer,
 * and this skill has a unique name, so the exact value is not load-bearing.
 */
const BUNDLED_RANK = 600;

/** Package root, so the default asset directory resolves regardless of cwd. */
const PACKAGE_ROOT = fileURLToPath(new URL('..', import.meta.url));

/** Shipped skill directory. */
const DEFAULT_ASSET_ROOT = join(PACKAGE_ROOT, 'assets', SKILL_NAME);

/** One-line trigger text for the catalog (frontmatter `whenToUse` overrides it). */
const FALLBACK_WHEN_TO_USE =
  'Building, validating, shipping or iterating an industrial solver or simulation-computing system: contract, solver protocol, gates and evidence, version iteration, multi-domain porting.';

const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u;

/**
 * Read a `key: value` line out of a frontmatter block.
 * @param front - the block between the `---` fences.
 * @param key - the key to read.
 * @returns the unquoted value, or undefined when the key is absent.
 */
function frontmatterValue(front, key) {
  const line = new RegExp(`^${key}:[ \\t]*(.+)$`, 'm').exec(front);
  return line?.[1]?.trim().replace(/^["']|["']$/gu, '');
}

/**
 * Parse one SKILL.md into its metadata and body.
 * @param raw - the complete file contents.
 * @param path - the file path, for error messages.
 * @returns the declared name, description, whenToUse and the body after the frontmatter.
 */
function parseSkill(raw, path) {
  if (raw.charCodeAt(0) === 0xfeff) {
    throw new Error(`skill-industrial-solver: ${path} starts with a BOM; the registry requires a bare "---" on line 1`);
  }
  const frontmatter = FRONTMATTER.exec(raw);
  if (frontmatter?.[1] === undefined) throw new Error(`skill-industrial-solver: ${path} has no YAML frontmatter`);
  const declaredName = frontmatterValue(frontmatter[1], 'name');
  if (declaredName !== SKILL_NAME) {
    throw new Error(`skill-industrial-solver: ${path} declares name "${declaredName ?? ''}", expected "${SKILL_NAME}"`);
  }
  for (const forbidden of ['modelInvocable', 'userInvocable', 'disableModelInvocation']) {
    if (frontmatterValue(frontmatter[1], forbidden) !== undefined) {
      throw new Error(`skill-industrial-solver: ${path} uses the retired frontmatter field "${forbidden}"; use "disable-model-invocation" / "user-invocable"`);
    }
  }
  const description = frontmatterValue(frontmatter[1], 'description');
  if (description === undefined || description.length === 0) {
    throw new Error(`skill-industrial-solver: ${path} has no description`);
  }
  const whenToUse = frontmatterValue(frontmatter[1], 'whenToUse') ?? FALLBACK_WHEN_TO_USE;
  return { description, whenToUse, content: raw.slice(frontmatter[0].length).trim() };
}

/**
 * Resolve the directory the skill body is served from.
 * @param config - the row's config; `assetRoot` overrides the shipped directory.
 * @returns an absolute directory containing SKILL.md.
 */
function resolveAssetRoot(config) {
  const assetRoot = config?.assetRoot ?? DEFAULT_ASSET_ROOT;
  if (typeof assetRoot !== 'string' || !isAbsolute(assetRoot)) {
    throw new Error('skill-industrial-solver: assetRoot must be an absolute directory');
  }
  if (!statSync(assetRoot).isDirectory()) {
    throw new Error(`skill-industrial-solver: assetRoot is not a directory: ${assetRoot}`);
  }
  if (!statSync(join(assetRoot, 'SKILL.md')).isFile()) {
    throw new Error(`skill-industrial-solver: assetRoot has no SKILL.md: ${assetRoot}`);
  }
  return assetRoot;
}

/**
 * Register the skill with the profile's skill registry.
 * @param ctx - the plugin context, carrying the registry as `skills`.
 * @param config - the row's config; `assetRoot` overrides the shipped directory.
 */
export function apply(ctx, config = {}) {
  const assetRoot = resolveAssetRoot(config);
  const locator = join(assetRoot, 'SKILL.md');
  const { description, whenToUse } = parseSkill(readFileSync(locator, 'utf8'), locator);

  const summary = {
    name: SKILL_NAME,
    description,
    whenToUse,
    invocation: { modelInvocable: true, userInvocable: true },
    provider: PROVIDER,
    source: SOURCE,
    rank: BUNDLED_RANK,
    resourceBase: { kind: 'directory', path: assetRoot },
    locator,
  };

  ctx.skills.registerProvider(() => ({
    name: PROVIDER,
    list: () => Promise.resolve([summary]),
    async get(_candidate, options = {}) {
      const raw = await readFile(locator, { encoding: 'utf8', signal: options.signal });
      const { rank: _rank, locator: _locator, ...rest } = summary;
      return { ...rest, content: parseSkill(raw, locator).content };
    },
  }));
}
