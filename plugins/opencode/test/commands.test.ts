import test from 'node:test'
import assert from 'node:assert/strict'
import { command } from '../src/rpc.ts'

test('OpenCode slash commands are native and activation is local unless explicit', () => {
  assert.deepEqual(command('lux'), { verb: 'status' })
  assert.deepEqual(command('lux', 'enable'), { verb: 'enable', scope: 'local' })
  assert.deepEqual(command('lux/disable', 'project'), { verb: 'disable', scope: 'project' })
  assert.deepEqual(command('lux/ping'), { verb: 'ping' })
  for (const [name, arg] of [['lux', 'y'], ['lux', 'enable extra'], ['lux/ping', 'other'],
    ['lux:enable', 'project'], ['lux', 'disable project now'], ['lux', 'enable /tmp']] as const) {
    assert.throws(() => command(name, arg))
  }
})
