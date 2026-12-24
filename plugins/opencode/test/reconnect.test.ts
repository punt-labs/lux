import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { Reconnect } from '../src/reconnect.ts'
import { ConnectionSettings } from '../src/connection-settings.ts'
import type { Plugin } from '@opencode/plugin'
import type { Sidebar } from '../src/rpc.ts'

const down: Sidebar = { status: 'disconnected', scenes: [], wake: false }
const up: Sidebar = { ...down, status: 'connected' }

test('Display offline keeps its distinct status and retries until the Display returns', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const offline: Sidebar = { ...up, status: 'offline' }
  let calls = 0
  const watch = new Reconnect(
    () => 'a',
    async () => (++calls === 1 ? offline : up),
    () => undefined,
  )
  assert.equal(watch.observe('a', offline).status, 'offline')
  await setImmediate()
  assert.equal(calls, 1)
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(calls, 2)
  assert.equal(watch.observe('a', up).status, 'connected')
  t.mock.timers.tick(30000)
  assert.equal(calls, 2)
})

test('off wins during storage failure and cancelled writes cannot re-enable the connection', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let value: unknown = true
  let writes = 0
  let failure = true
  const storage = {
    get: async () => value,
    set: async (_: string, next: boolean) => {
      writes++
      if (failure) {
        throw Error('cannot save')
      }
      value = next
    },
  } as unknown as Plugin.Context['storage']
  const stop = new AbortController()
  const settings = new ConnectionSettings(storage, stop.signal)
  await assert.rejects(settings.save('a', false), /cannot save/)
  assert.equal(await settings.read('a'), false)
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(writes, 2)
  await assert.rejects(settings.save('a', true), /cannot save/)
  await assert.rejects(settings.read('a'), /retrying/)
  failure = false
  const earlier = settings.save('a', true)
  await settings.save('a', false)
  await earlier
  t.mock.timers.tick(60000)
  assert.equal(value, false)
  assert.equal(writes, 4)
  value = 'invalid'
  await assert.rejects(settings.read('a'), /Invalid/)
  failure = true
  await assert.rejects(settings.save('a', true))
  stop.abort()
  t.mock.timers.tick(60000)
  await setImmediate()
  assert.equal(writes, 5)
})

test('a second outage before the first connected sidebar render still retries', async () => {
  let attempts = 0
  const watch = new Reconnect(
    () => 'a',
    async () => {
      attempts++
      return up
    },
    () => undefined,
  )
  watch.observe('a', down)
  await setImmediate()
  watch.observe('a', down)
  assert.equal(attempts, 2)
  watch.dispose()
})

test('an explicit disconnect stays idle across subsequent reads', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let attempts = 0
  const watch = new Reconnect(
    () => 'a',
    async () => {
      attempts++
      return down
    },
    (id) => {
      watch.observe(id, down)
    },
  )
  watch.observe('a', down)
  await setImmediate()
  for (let i = 0; i < 10; i++) {
    assert.equal(watch.observe('a', down).status, 'disconnected')
    t.mock.timers.tick(30000)
  }
  assert.equal(attempts, 1)
})

test('permission problems remain visible while automatic attempts back off', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let attempts = 0
  const watch = new Reconnect(
    () => 'a',
    async () => (++attempts === 1 ? { ...down, status: 'permission' } : up),
    () => undefined,
  )
  watch.observe('a', down)
  await setImmediate()
  assert.equal(watch.observe('a', down).status, 'permission')
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(attempts, 2)
  assert.equal(watch.observe('a', up).status, 'connected')
})

test('retry delay doubles to 30 seconds, stays capped indefinitely and resets after success', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let calls = 0
  let online = false
  const refresh: string[] = []
  const watch = new Reconnect(
    () => 'a',
    async () => {
      calls++
      if (!online) {
        throw Error('offline')
      }
      return up
    },
    (id) => refresh.push(id),
  )
  assert.equal(watch.observe('a', down).status, 'reconnecting')
  await setImmediate()
  for (const ms of [500, 1000, 2000, 4000, 8000, 16000, ...Array<number>(100).fill(30000)]) {
    const before = calls
    t.mock.timers.tick(ms - 1)
    assert.equal(watch.observe('a', down).status, 'reconnecting')
    assert.equal(calls, before)
    t.mock.timers.tick(1)
    await setImmediate()
    assert.equal(calls, before + 1)
  }
  online = true
  t.mock.timers.tick(30000)
  await setImmediate()
  assert.deepEqual(refresh, ['a'])
  assert.equal(watch.observe('a', up), up)
  online = false
  watch.observe('a', down)
  await setImmediate()
  const before = calls
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(calls, before + 1)
  watch.reset()
  t.mock.timers.tick(60000)
  assert.equal(calls, before + 1)
})

test('route switches, explicit disconnect and disposal cancel outstanding attempts', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let current = 'a'
  const pending = Promise.withResolvers<Sidebar>()
  let signal: AbortSignal | undefined
  let calls = 0
  const watch = new Reconnect(
    () => current,
    async (id, cancel) => {
      calls++
      if (id === 'a') {
        throw Error('offline')
      }
      signal = cancel
      return pending.promise
    },
    () => assert.fail('stale refresh'),
  )
  watch.observe('a', down)
  await setImmediate()
  current = 'b'
  t.mock.timers.tick(500)
  assert.equal(calls, 1)
  assert.equal(watch.observe('a', down), down)
  watch.observe('b', down)
  watch.observe('b', down)
  assert.equal(calls, 2)
  watch.dispose()
  assert.ok(signal?.aborted)
  pending.reject(Error('late'))
  await setImmediate()
  assert.equal(watch.observe('b', down), down)
  t.mock.timers.tick(60000)
  assert.equal(calls, 2)
})
