/** Collect V8 coverage including non-imported files and the stdio child process. */
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { checkCoverage } from './quality.ts'
import { generated, packageRoot, packageFiles, runtime } from './sources.ts'

const reports = mkdtempSync(join(tmpdir(), 'lux-coverage-'))
const tests = packageFiles.filter((f) => f.startsWith('test/') && f.endsWith('.test.ts'))
assert.ok(tests.length, 'No plugin unit tests discovered')
try {
  const result = spawnSync(
    process.execPath,
    [
      'node_modules/c8/bin/c8.js',
      '--all',
      '--src=src',
      '--include=src/**',
      '--extension=.ts',
      '--extension=.mjs',
      ...[...generated].map((file) => `--exclude=${file}`),
      '--reporter=text',
      '--reporter=json-summary',
      `--reports-dir=${reports}`,
      process.execPath,
      '--experimental-strip-types',
      '--test',
      '--test-reporter=tap',
      ...tests,
    ],
    {
      cwd: packageRoot,
      encoding: 'utf8',
      maxBuffer: 16 * 1024 * 1024,
      stdio: ['ignore', 'pipe', 'inherit'],
    },
  )
  if (result.error) {
    throw result.error
  }
  process.stdout.write(result.stdout)
  if (result.status !== 0) {
    throw Error(`Unit test process failed: ${result.signal ?? result.status}`)
  }
  const passed = Number(/^# pass (\d+)$/m.exec(result.stdout)?.[1] ?? 0)
  const summary: unknown = JSON.parse(readFileSync(join(reports, 'coverage-summary.json'), 'utf8'))
  const baseline: unknown = JSON.parse(
    readFileSync(join(packageRoot, 'coverage-baseline.json'), 'utf8'),
  )
  checkCoverage(
    summary,
    baseline,
    runtime.map((file) => resolve(packageRoot, file)),
    passed,
  )
} finally {
  rmSync(reports, { recursive: true, force: true })
}
