import test from 'node:test'
import assert from 'node:assert/strict'
import { options, pick } from '../src/controls.ts'

test('picker offers actions, not model prompts, and cancel or a switch stops dispatch', async () => {
  const values: string[] = options.map(option => option.value)
  assert.equal(values.length, new Set(values).size)
  for (const verb of ['status', 'scene-show', 'scene-ls', 'frame-ls', 'display-screenshot', 'topic-recv']) {
    assert.ok(values.includes(verb))
  }
  let id = 'first'
  assert.equal(await pick(() => id, async () => undefined), undefined)
  assert.equal(await pick(() => id, async () => 'ping'), 'ping')
  assert.equal(await pick(() => id, async () => { id = 'second'; return 'scene-clear' }), undefined)
})
