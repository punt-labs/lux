import test from 'node:test'
import assert from 'node:assert/strict'
import { options, pick, lines } from '../src/controls.ts'

test('picker offers actions, not model prompts, and cancel or a switch stops dispatch', async () => {
  const values: string[] = options.map(option => option.value)
  assert.equal(values.length, new Set(values).size)
  assert.ok(options.every(item => `${item.title} ${item.description}`.length <= 49))
  for (const verb of ['status', 'scene-show', 'scene-ls', 'frame-ls', 'display-screenshot', 'topic-recv']) {
    assert.ok(values.includes(verb))
  }
  let id = 'first'
  assert.equal(await pick(() => id, async () => undefined), undefined)
  assert.equal(await pick(() => id, async () => 'ping'), 'ping')
  assert.equal(await pick(() => id, async () => { id = 'second'; return 'scene-clear' }), undefined)
})

test('summary retains the pending count at narrow widths and never invents a connection', () => {
  const status = { display: 'ready' as const, pending: 4, owner: 'abcd12' }
  for (const width of [8, 14, 22, 32, 44, 58, 120]) {
    const compact = lines(width, true, status, 0)
    assert.equal(compact.length, 1)
    assert.ok(compact[0]!.includes('4'))
    assert.ok(lines(width, false, status, 0).every(line => line.length <= width))
  }
  assert.match(lines(38, false, status, 30).join(' '), /4 pending.*Wake off/)
  assert.ok(lines(26, false, { ...status, display: 'unavailable' }, 60).every(line => line.length <= 26))
  assert.match(lines(65, true, status, 10)[0]!, /4 pending.*Display ready.*Wake off/)
  assert.doesNotMatch(lines(70, false, undefined, 0).join(' '), /ready|abcd12|pending: 0/)
})
