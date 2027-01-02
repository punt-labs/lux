import assert from 'node:assert/strict'
import { chmodSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { load } from './host/room.mjs'

await test('only a private demo directory may supply the observer socket', (t) => {
  const root = mkdtempSync(join(tmpdir(), 'lux-demo-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const state = join(root, 'test.json')
  function read(path: string) {
    writeFileSync(state, JSON.stringify({ root: path, display: ':42', hub_port: 1234 }))
    return load(state)
  }
  assert.equal(read(root).root, root)
  const link = join(root, 'lux-demo-link')
  symlinkSync(root, link, 'dir')
  assert.throws(() => read(link))
  assert.throws(() => read(join(root, 'missing')))
  chmodSync(root, 0o755)
  assert.throws(() => read(root))
})
