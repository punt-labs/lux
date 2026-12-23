import assert from 'node:assert/strict'
import test from 'node:test'
import { checkCoverage, checkPackage, requireInputs } from '../scripts/quality.ts'

test('missing, empty or regressed coverage cannot pass the gate', () => {
  const baseline = { lines: 70, statements: 70, branches: 70, functions: 70 }
  const metric = { pct: 80, total: 10, covered: 8 }
  const summary = { lines: metric, statements: metric, branches: metric, functions: metric }
  const report = { total: summary, '/src/one.ts': summary }
  checkCoverage(report, baseline, ['/src/one.ts'], 2)
  assert.throws(() => checkCoverage(report, baseline, ['/src/new.ts'], 2), /missing/)
  assert.throws(() => checkCoverage(report, baseline, ['/src/one.ts'], 0), /zero/)
  for (const name of Object.keys(baseline)) {
    assert.throws(
      () => checkCoverage(report, { ...baseline, [name]: 81 }, ['/src/one.ts'], 2),
      /below/,
    )
  }
})

test('a narrowed compiler include or missing package export is an error', () => {
  assert.throws(
    () => requireInputs(['src/one.ts', 'test/one.mjs'], ['src/one.ts'], 'compiler'),
    /test\/one.mjs/,
  )
  const files = ['src/index.ts', 'src/tui.ts', 'src/rpc.ts', 'src/stdio.mjs']
  const exports = { '.': './src/index.ts', './tui': './src/tui.ts', './rpc': './src/rpc.ts' }
  checkPackage(files, files, exports)
  assert.throws(() => checkPackage(files, files.slice(0, 3), exports), /stdio/)
  assert.throws(() => checkPackage(files, files, { ...exports, './rpc': '../outside.ts' }), /rpc/)
})
