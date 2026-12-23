/** Pure checks shared by the package gates and their negative tests. */
import assert from 'node:assert/strict'
import { z } from 'zod'

/** Report the missing paths, not just a mismatch in counts. */
export function requireInputs(expected: string[], actual: string[], gate: string) {
  const checked = new Set(actual)
  assert.ok(expected.length, `${gate}: empty input inventory`)
  const missing = expected.filter((file) => !checked.has(file))
  assert.equal(missing.length, 0, `${gate}: missing ${missing.join(', ')}`)
}

/** Compare the tarball against tracked sources and the host's three public imports. */
export function checkPackage(
  expected: string[],
  packed: string[],
  entries: Record<string, string>,
) {
  requireInputs(expected, packed, 'npm pack')
  assert.deepEqual(entries, {
    '.': './src/index.ts',
    './tui': './src/tui.ts',
    './rpc': './src/rpc.ts',
  })
  for (const [entry, path] of Object.entries(entries)) {
    assert.ok(packed.includes(path.slice(2)), `Missing export ${entry}`)
  }
  assert.ok(packed.includes('src/stdio.mjs'), 'Missing stdio transport')
  const allowed = new Set([...expected, 'README.md', 'LICENSE', 'package.json'])
  assert.deepEqual(
    packed.filter((path) => !allowed.has(path)),
    [],
    'Unexpected files in runtime package',
  )
}

const percent = z.number().min(0).max(100)
const minimum = z.strictObject({
  lines: percent,
  statements: percent,
  branches: percent,
  functions: percent,
})
const metric = z.object({
  pct: percent,
  total: z.number().int().nonnegative(),
  covered: z.number().int().nonnegative(),
})
const report = z.record(
  z.string(),
  z.object({ lines: metric, statements: metric, branches: metric, functions: metric }),
)

/** Include files never loaded by unit tests. A green empty test run is not coverage. */
export function checkCoverage(raw: unknown, baseline: unknown, files: string[], passed: number) {
  assert.ok(passed > 0, 'zero passing tests')
  const results = report.parse(raw)
  const floor = minimum.parse(baseline)
  requireInputs(files, Object.keys(results), 'coverage')
  const total = results.total
  assert.ok(total, 'Missing total coverage')
  for (const file of files) {
    assert.ok(results[file]?.lines.covered, `No lines exercised: ${file}`)
  }
  for (const name of minimum.keyof().options) {
    assert.ok(
      total[name].total > 0 && total[name].pct >= floor[name],
      `${name}: ${total[name].pct}% below ${floor[name]}%`,
    )
  }
}
