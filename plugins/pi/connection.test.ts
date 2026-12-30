import assert from 'node:assert/strict'
import { setImmediate } from 'node:timers/promises'
import test from 'node:test'
import { Connection, type Lease } from './connection.ts'

class Fixture {
  saved = false
  readonly lost = new AbortController()
  readonly messages: string[] = []
  closed = 0
  opened = 0
  readonly lease = {
    lost: this.lost.signal,
    close: async (): Promise<void> => {
      this.closed++
    },
  }
  read = async (): Promise<boolean> => this.saved
  save = async (on: boolean): Promise<void> => {
    this.saved = on
  }
  open = async (): Promise<Lease> => {
    this.opened++
    return this.lease
  }
  report = (message: string): void => {
    this.messages.push(message)
  }
}

await test('restore, enable, disable and reload follow intent, not the last socket', async (): Promise<void> => {
  const f = new Fixture()
  const first = new Connection(f)
  await first.restore()
  assert.equal(f.opened, 0)
  await first.choose(true)
  assert.equal(first.current, f.lease)
  await first.choose(true)
  assert.match(f.messages.at(-1) ?? '', /already connected/)
  assert.equal(f.opened, 1)
  await first.stop()
  assert.equal(f.closed, 1)
  assert.equal(f.saved, true)
  const second = new Connection(f)
  await second.restore()
  assert.equal(second.current, f.lease)
  await second.choose(false)
  assert.equal(second.current, undefined)
  assert.equal(f.closed, 2)
  const third = new Connection(f)
  await third.restore()
  assert.equal(f.opened, 2)
})

for (const action of ['disconnect', 'shutdown'])
  await test(`${action} waits for the current lease to close`, async (): Promise<void> => {
    const f = new Fixture()
    const gate = Promise.withResolvers<void>()
    f.lease.close = (): Promise<void> => gate.promise
    const c = new Connection(f)
    await c.choose(true)
    let done = false
    const closing = (action === 'disconnect' ? c.choose(false) : c.stop()).then((): void => {
      done = true
    })
    await setImmediate()
    assert.equal(c.current, undefined)
    assert.equal(done, false)
    gate.resolve()
    await closing
    assert.ok(done)
  })

await test('a stuck close warns without blocking shutdown indefinitely', async (t: import('node:test').TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  f.lease.close = (): Promise<void> => Promise.withResolvers<void>().promise
  const c = new Connection(f)
  await c.choose(true)
  const stopped = c.stop()
  t.mock.timers.tick(3000)
  await stopped
  assert.match(f.messages.at(-1) ?? '', /could not confirm cleanup/)
})

await test('restore is single-flight and cannot replace an established lease', async (): Promise<void> => {
  const f = new Fixture()
  f.saved = true
  const c = new Connection(f)
  await Promise.all([c.restore(), c.restore()])
  await c.restore()
  assert.equal(f.opened, 1)
  await c.stop()
})

await test('shutdown drains writes before a replacement session starts', async (): Promise<void> => {
  const f = new Fixture()
  const gate = Promise.withResolvers<void>()
  f.save = async (on: boolean): Promise<void> => {
    if (on) await gate.promise
    f.saved = on
  }
  const old = new Connection(f)
  const starting = old.choose(true)
  await setImmediate()
  const replacement = new Connection(f)
  const switched = old.stop().then((): Promise<void> => replacement.choose(false))
  await setImmediate()
  gate.resolve()
  await Promise.all([starting, switched])
  assert.equal(f.saved, false)
})

await test('retire a late handshake after shutdown or disconnect', async (): Promise<void> => {
  for (const shutdown of [false, true]) {
    const f = new Fixture()
    const pending = Promise.withResolvers<Lease>()
    f.open = (): Promise<Lease> => pending.promise
    const c = new Connection(f)
    const connecting = c.choose(true)
    await setImmediate()
    if (shutdown) await c.stop()
    else await c.choose(false)
    pending.resolve(f.lease)
    await connecting
    assert.equal(c.current, undefined)
    assert.equal(f.closed, 1)
    assert.equal(f.saved, shutdown)
  }
})

await test('a lease lost before readiness is closed and retried', async (t: import('node:test').TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const open = f.open
  f.open = async (): Promise<Lease> => ({
    lost: AbortSignal.abort(),
    close: async (): Promise<void> => {
      throw Error('uncertain cleanup')
    },
  })
  const c = new Connection(f)
  await c.choose(true)
  assert.equal(c.current, undefined)
  assert.match(f.messages.join(' '), /cleanup/)
  assert.match(f.messages.join(' '), /Retrying/)
  f.open = open
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(c.current, f.lease)
  await c.stop()
})

await test('a failed handshake after cancellation never schedules a retry', async (): Promise<void> => {
  const f = new Fixture()
  const pending = Promise.withResolvers<Lease>()
  f.open = (): Promise<Lease> => pending.promise
  const c = new Connection(f)
  const opening = c.choose(true)
  await setImmediate()
  await c.stop()
  pending.reject(Error('aborted'))
  await opening
  assert.deepEqual(f.messages, [])
})

await test('a stale preference read cannot reconnect after off', async (): Promise<void> => {
  const f = new Fixture()
  const read = Promise.withResolvers<boolean>()
  f.read = (): Promise<boolean> => read.promise
  const c = new Connection(f)
  const restoring = c.restore()
  await c.choose(false)
  read.resolve(true)
  await restoring
  assert.equal(f.opened, 0)
})

await test('serialize an in-flight on save before the superseding off', async (): Promise<void> => {
  const f = new Fixture()
  const gate = Promise.withResolvers<void>()
  f.save = async (on: boolean): Promise<void> => {
    if (on) await gate.promise
    f.saved = on
  }
  const c = new Connection(f)
  const first = c.choose(true)
  await setImmediate()
  const last = c.choose(false)
  gate.resolve()
  await Promise.all([first, last])
  assert.equal(f.saved, false)
  assert.equal(f.opened, 0)
})

await test('failed off closes immediately and retries only the save', async (t: import('node:test').TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const c = new Connection(f)
  await c.choose(true)
  const save = f.save
  f.save = async (): Promise<void> => {
    throw Error('disk')
  }
  const disabling = c.choose(false)
  assert.equal(f.closed, 1)
  await disabling
  assert.match(f.messages.join(' '), /restart/i)
  f.save = save
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(f.saved, false)
  assert.equal(f.opened, 1)
})

await test('retry read and transport failures, then cancel a lost-socket retry', async (t: import('node:test').TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  f.saved = true
  const read = f.read
  const open = f.open
  f.read = async (): Promise<boolean> => {
    throw Error('disk')
  }
  const c = new Connection(f)
  await c.restore()
  f.read = read
  f.open = async (): Promise<Lease> => {
    throw Error('offline')
  }
  t.mock.timers.tick(500)
  await setImmediate()
  f.open = open
  t.mock.timers.tick(1000)
  await setImmediate()
  assert.equal(c.current, f.lease)
  f.lost.abort()
  assert.equal(c.current, undefined)
  await c.choose(false)
  t.mock.timers.tick(60000)
  await setImmediate()
  assert.equal(f.opened, 1)
})
