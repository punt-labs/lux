import assert from 'node:assert/strict'
import test from 'node:test'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

test('release builder rejects a mismatched version before writing a bundle', () => {
  assert.throws(() => execFileSync('.venv/bin/python',['tools/opencode_release.py','999.0.0'],{stdio:'pipe'}), /version mismatch/)
  const version = readFileSync('pyproject.toml','utf8').match(/^version = "([^"]+)"/m)[1]
  execFileSync('.venv/bin/python',['tools/opencode_release.py',version])
  const manifest = JSON.parse(readFileSync('src/punt_lux/installation/bundles.json'))
  for (const name of ['opencode','pi','devin']) assert.match(manifest[name], /^[0-9a-f]{64}$/)
  assert.equal(manifest.version,version)
})
