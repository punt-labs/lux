/** Verify the compiler inputs and the contents of a clean, offline npm pack. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative, resolve } from 'node:path'
import ts from 'typescript'
import { z } from 'zod'
import { checkPackage, requireInputs } from './quality.ts'
import { packageRoot, packageFiles, generated } from './sources.ts'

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
})
const pkg = manifest.parse(JSON.parse(readFileSync(join(packageRoot, 'package.json'), 'utf8')))
const lock = z
  .object({ version: z.string(), packages: z.object({ '': z.object({ version: z.string() }) }) })
  .parse(JSON.parse(readFileSync(join(packageRoot, 'package-lock.json'), 'utf8')))
assert.equal(lock.version, pkg.version)
assert.equal(lock.packages[''].version, pkg.version)

const scratch = mkdtempSync(join(tmpdir(), 'lux-pack-'))
try {
  const output = execFileSync(
    'npm',
    ['pack', '--offline', '--ignore-scripts', '--json', '--pack-destination', scratch],
    { cwd: packageRoot, encoding: 'utf8' },
  )
  const [archive] = z
    .tuple([z.object({ filename: z.string().regex(/^[\w.-]+\.tgz$/) })])
    .parse(JSON.parse(output))
  const contents = execFileSync('tar', ['-tzf', resolve(scratch, archive.filename)], {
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
