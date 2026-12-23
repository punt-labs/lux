import assert from 'node:assert/strict'
import test from 'node:test'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

await test('release builder rejects a mismatched version before writing a bundle', () => {
  assert.throws(
    () =>
      execFileSync('.venv/bin/python', ['tools/opencode_release.py', '999.0.0'], { stdio: 'pipe' }),
    /version mismatch/,
  )
  const version = readFileSync('pyproject.toml', 'utf8').match(/^version = "([^"]+)"/m)?.[1]
  assert.ok(version, 'Missing project version')
  execFileSync('.venv/bin/python', ['tools/opencode_release.py', version])
  /** @type {unknown} */
  const manifest = JSON.parse(readFileSync('src/punt_lux/installation/bundles.json', 'utf8'))
  assert.ok(manifest && typeof manifest === 'object' && 'version' in manifest)
  assert.ok('opencode' in manifest && 'pi' in manifest && 'devin' in manifest)
  for (const digest of [manifest.opencode, manifest.pi, manifest.devin]) {
    assert.ok(typeof digest === 'string')
    assert.match(digest, /^[0-9a-f]{64}$/)
  }
  assert.equal(manifest.version, version)
})
