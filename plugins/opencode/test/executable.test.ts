import assert from 'node:assert/strict'
import test from 'node:test'
import { isAbsolute } from 'node:path'
import { executable } from '../scripts/executable.ts'

test('build tools ignore relative and package-local search paths', () => {
  assert.throws(
    () => executable('git', '.:node_modules/.bin:/tmp/node_modules/.bin'),
    /Cannot find/,
  )
  assert.ok(isAbsolute(executable('git')))
  assert.ok(isAbsolute(executable('npm')))
})
