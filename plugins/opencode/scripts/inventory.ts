/** Verify the compiler inputs and the contents of a clean, offline npm pack. */
import { executable } from './executable.ts'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative, resolve } from 'node:path'
import ts from 'typescript'
import { z } from 'zod'
import { checkPackage, requireInputs } from './quality.ts'
import { packageRoot, packageFiles, generated, root, sources } from './sources.ts'

const config = ts.getParsedCommandLineOfConfigFile(
  join(packageRoot, 'tsconfig.json'),
  {},
  {
    ...ts.sys,
    onUnRecoverableConfigFileDiagnostic(error) {
      throw Error(ts.flattenDiagnosticMessageText(error.messageText, '\n'))
    },
  },
)
assert.ok(config && !config.errors.length, 'Invalid plugin tsconfig')
for (const key of [
  'strict',
  'noEmit',
  'noUnusedLocals',
  'noUnusedParameters',
  'allowJs',
  'checkJs',
  'noUncheckedIndexedAccess',
] as const) {
  assert.equal(config.options[key], true, `Required compiler setting: ${key}`)
}
assert.ok(!config.options.skipLibCheck, 'SDK declarations must be checked')
requireInputs(
  packageFiles,
  config.fileNames.map((file) => relative(packageRoot, file)),
  'compiler',
)
requireInputs([...generated], packageFiles, 'generated source')
const manifest = z.object({
  name: z.literal('@punt-labs/lux-opencode'),
  version: z.string(),
  exports: z.record(z.string(), z.string()),
  dependencies: z.record(z.string(), z.string()),
  engines: z.object({ node: z.string() }),
  scripts: z.record(z.string(), z.string()),
})
const pkg = manifest.parse(JSON.parse(readFileSync(join(packageRoot, 'package.json'), 'utf8')))
requireInputs(
  ['check', 'generated', 'format:check', 'lint', 'typecheck', 'coverage', 'test', 'test:installed'],
  Object.keys(pkg.scripts),
  'required scripts',
)
const paths = z.array(z.string().min(1)).nonempty()
const host = z.object({
  target_tier: z.int().min(1).max(3),
  verified_tier: z.null(),
  dependencies: paths,
  features: paths,
  delivery: z.enum(['manual', 'manual-or-opt-in-wake']),
  source: z.string(),
  published_root: z.string(),
  install: z.string(),
  transport: z.string(),
  host_minimum: paths,
  inputs: paths,
  checks: paths,
})
const catalog = z
  .object({
    schema_version: z.literal(1),
    product: z.literal('punt-lux'),
    version_source: z.literal('pyproject.toml#project.version'),
    harnesses: z.strictObject({
      claude: host,
      pi: host,
      devin: host,
      opencode: host.extend({
        host_target: z.string(),
        node_minimum: z.string(),
        helpers: paths,
        verified_tier: z.literal(3).nullable(),
        verified_environment: z.literal('linux-local-cli'),
        verified_version: z.string(),
        verified_delivery: z.tuple([z.literal('manual'), z.literal('opt-in-wake')]),
        verified_sha256: z.string().regex(/^[0-9a-f]{64}$/),
        evidence: z.literal('plugins/opencode/README.md#installed-evidence'),
      }),
    }),
  })
  .parse(JSON.parse(readFileSync(join(root, 'plugins/catalog.json'), 'utf8')))
for (const [id, item] of Object.entries(catalog.harnesses)) {
  assert.equal(item.source, id === 'claude' ? 'plugin' : `plugins/${id}`)
  assert.equal(item.published_root, id === 'claude' ? 'plugin' : `${id}.zip`)
  assert.equal(item.install, id === 'claude' ? 'git-subdir' : 'wheel')
  assert.equal(
    item.transport,
    {
      claude: 'streamable-http',
      devin: 'streamable-http',
      pi: 'native-cli',
      opencode: 'native-mcp',
    }[id],
  )
  for (const file of [item.source, ...item.inputs, ...item.checks]) {
    assert.ok(existsSync(join(root, file)), `Missing ${id} input: ${file}`)
  }
}
const native = catalog.harnesses.opencode
if (native.verified_tier !== null) {
  assert.equal(native.verified_version, native.host_target)
  assert.equal(native.verified_tier, native.target_tier)
  const evidence = readFileSync(join(packageRoot, 'README.md'), 'utf8')
  assert.ok(evidence.includes(native.verified_sha256))
  for (let i = 1; i <= 15; i++) {
    assert.ok(evidence.includes(`| HOST-${i} |`))
  }
}
assert.equal(pkg.engines.node, `>=${native.node_minimum}`)
assert.equal(native.host_target, pkg.dependencies['@opencode/plugin'])
assert.equal(native.source, relative(root, packageRoot))
requireInputs(native.helpers, sources, 'standalone helpers')
const lock = z
  .object({ version: z.string(), packages: z.object({ '': z.object({ version: z.string() }) }) })
  .parse(JSON.parse(readFileSync(join(packageRoot, 'package-lock.json'), 'utf8')))
assert.equal(lock.version, pkg.version)
assert.equal(lock.packages[''].version, pkg.version)

const scratch = mkdtempSync(join(tmpdir(), 'lux-pack-'))
try {
  const output = execFileSync(
    executable('npm'),
    ['pack', '--offline', '--ignore-scripts', '--json', '--pack-destination', scratch],
    { cwd: packageRoot, encoding: 'utf8' },
  )
  const [archive] = z
    .tuple([z.object({ filename: z.string().regex(/^[\w.-]+\.tgz$/) })])
    .parse(JSON.parse(output))
  const contents = execFileSync(executable('tar'), ['-tzf', resolve(scratch, archive.filename)], {
    encoding: 'utf8',
  })
    .trim()
    .split('\n')
  const packed = contents.map((file) => file.replace(/^package\//, ''))
  checkPackage(
    packageFiles.filter((file) => file.startsWith('src/')),
    packed,
    pkg.exports,
  )
  console.log(
    `${packageFiles.length} source files type-checked; ${packed.length} files packed; all public entry points present.`,
  )
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
