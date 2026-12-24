/** Drive the same manager methods used by the terminal across independent plugin runs. */
import assert from 'node:assert/strict'
import { setImmediate } from 'node:timers/promises'
import test, { type TestContext } from 'node:test'
import type { Plugin } from '@opencode/plugin'
import { registerManager } from '../src/manager.ts'
import { Sessions } from '../src/sessions.ts'
import { Notices } from '../src/notices.ts'
import { DeliverySettings } from '../src/delivery-settings.ts'

type Handler = (input: object, options: { signal: AbortSignal }) => Promise<unknown>
const id = 'ses_original'
const signal = new AbortController().signal

function fixture(t: TestContext) {
  const values = new Map<string, unknown>()
  const effects: string[] = []
  const denied = new Set<string>()
  const faults = {
    onSubscribe: undefined as (() => Promise<void>) | undefined,
    write: false,
    read: false,
    subscription: false,
    block: undefined as (() => Promise<void>) | undefined,
  }
  const storage = {
    async scan({ prefix }: { prefix: string }) {
      if (faults.read) {
        throw Error('unreadable')
      }
      return {
        entries: [...values]
          .filter(([key]) => key.startsWith(prefix))
          .map(([key, value]) => ({ key, value })),
      }
    },
    async remove(key: string) {
      values.delete(key)
    },
    async get(key: string) {
      if (faults.read) {
        throw Error('unreadable')
      }
      return values.get(key)
    },
    async set(key: string, value: unknown) {
      if (faults.write) {
        throw Error('storage failed')
      }
      values.set(key, value)
    },
  } as unknown as Plugin.Context['storage']
  async function run(root = '/repo') {
    let methods!: Record<string, Handler>
    const stop = new AbortController()
    const notices = new Notices()
    const sessions = new Sessions({
      verify: async () => root,
      authorize: async (_, op, _signal, _manager, auto) => {
        if (auto && op === 'topic_subscribe') {
          await faults.block?.()
        }
        if (denied.has(op)) {
          assert.ok(auto)
          throw Error('denied')
        }
      },
      connect: async () => ({
        connectionID: 'owner',
        notices,
        checkpoint: async () => {
          effects.push('boundary')
          return notices.revision
        },
        close: async () => undefined,
        call: async (name, args) => {
          effects.push(name)
          if (name === 'topic_subscribe') {
            await faults.onSubscribe?.()
          }
          if (name.startsWith('topic_') && faults.subscription) {
            return { content: [], isError: true }
          }
          const prefix =
            name === 'topic_subscribe'
              ? 'subscribed:'
              : name === 'topic_unsubscribe'
                ? 'unsubscribed:'
                : 'pong'
          return { content: [{ type: 'text', text: prefix + String(args.topic ?? '') }] }
        },
      }),
    })
    const ctx = {
      storage,
      location: {},
      rpc: {
        register: (_: unknown, handlers: Record<string, Handler>) => {
          methods = handlers
          return { events: { emit: async () => undefined } }
        },
      },
    } as unknown as Plugin.Context
    await registerManager(ctx, sessions, stop.signal)
    const close = async () => {
      stop.abort()
      await sessions.close()
    }
    t.after(close)
    const invoke = (name: string, extra: object = {}, sessionID = id) =>
      methods[name]!({ sessionID, ...extra }, { signal })
    return {
      sessions,
      invoke,
      close,
      notices,
      wake: (enabled?: boolean | 'toggle') => invoke('wake', { enabled }),
      topic: (on: boolean) =>
        sessions.call(id, on ? 'topic_subscribe' : 'topic_unsubscribe', { topic: 'demo' }, signal),
    }
  }
  return { values, storage, effects, run, denied, faults }
}

test('fresh grant follows restored subscriptions; a backlog, fork and moved checkout cannot inherit a turn', async (t) => {
  const { run, effects } = fixture(t)
  const original = await run()
  await original.topic(true)
  await original.wake(true)
  await original.wake(true)
  assert.equal(effects.filter((x) => x === 'boundary').length, 1)
  await original.close()
  const next = await run()
  next.notices.accept({ kind: 'inbox', revision: 4, pending: true })
  const turns: string[] = []
  next.sessions.onDelivery((key) => turns.push(key))
  effects.length = 0
  await next.invoke('connect', { automatic: true })
  assert.deepEqual(effects, ['session_identify', 'topic_subscribe', 'boundary', 'ping'])
  assert.deepEqual(turns, [])
  assert.deepEqual(await next.wake(), { enabled: true })
  next.notices.accept({ kind: 'inbox', revision: 5, pending: true })
  assert.deepEqual(turns, [id])
  for (const [instance, key] of [
    [next, 'ses_fork'],
    [await run('/other'), id],
  ] as const) {
    assert.deepEqual(await instance.invoke('wake', {}, key), { enabled: false })
    assert.deepEqual(await instance.invoke('connect', { automatic: true }, key), {
      status: 'disconnected',
      scenes: [],
      wake: false,
    })
  }
  await next.invoke('disconnect')
  assert.deepEqual(await next.wake(), { enabled: false, requested: true })
  assert.match(JSON.stringify(await next.wake(true)), /paused/)
  assert.deepEqual(await next.wake('toggle'), { enabled: false })
  await next.invoke('connect')
  assert.deepEqual(await next.wake(), { enabled: false })
  await next.topic(false)
  await next.close()
  const last = await run()
  effects.length = 0
  await last.invoke('connect')
  assert.deepEqual(effects, ['session_identify', 'ping', 'scene_ls'])
})

test('failed off saves mute immediately, retry and stay off after a restart', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, faults } = fixture(t)
  const owner = await run()
  await owner.wake(true)
  faults.write = true
  assert.match(JSON.stringify(await owner.wake(false)), /retrying the save/)
  assert.equal(owner.sessions.grant(id), undefined)
  assert.match(JSON.stringify(await owner.invoke('sidebar')), /saving/)
  t.mock.timers.tick(500)
  await setImmediate()
  faults.write = false
  t.mock.timers.tick(1000)
  await setImmediate()
  await owner.close()
  const next = await run()
  assert.deepEqual(await next.wake(), { enabled: false })
  const other = await run('/different')
  faults.read = true
  assert.match(JSON.stringify(await other.invoke('sidebar')), /unavailable/)
})

test('permission and subscription failures back off until recovery without replaying a publish', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, denied, effects, faults } = fixture(t)
  const first = await run()
  await first.topic(true)
  await first.wake(true)
  await first.close()
  const next = await run()
  faults.subscription = true
  await next.invoke('connect')
  assert.match(JSON.stringify(await next.invoke('sidebar')), /retrying/)
  faults.subscription = false
  denied.add('wake')
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(next.sessions.grant(id), undefined)
  denied.clear()
  t.mock.timers.tick(1000)
  await setImmediate()
  assert.ok(next.sessions.grant(id))
  assert.equal(effects.filter((x) => x === 'topic_subscribe').length, 3)
  assert.ok(!effects.includes('topic_publish'))
})

test('disconnect pauses wake until connect; an explicit off while disconnected survives', async (t) => {
  const { run } = fixture(t)
  const owner = await run()
  await owner.invoke('connect')
  await owner.wake(true)
  await owner.invoke('disconnect')
  const paused = await owner.invoke('sidebar')
  assert.deepEqual(paused, {
    status: 'disconnected',
    wake: false,
    wakeRequested: true,
    delivery: 'paused',
    scenes: [],
  })
  await owner.invoke('connect')
  assert.deepEqual(await owner.wake(), { enabled: true })
  await owner.invoke('disconnect')
  await owner.wake(false)
  await owner.invoke('connect')
  assert.equal(owner.sessions.grant(id), undefined)
})

test('failed manual topic changes reconcile both ways on the same live owner', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, faults, effects } = fixture(t)
  const owner = await run()
  await owner.invoke('connect')
  for (const on of [true, false]) {
    faults.subscription = true
    assert.ok((await owner.topic(on)).isError)
    assert.match(JSON.stringify(await owner.invoke('sidebar')), /retrying/)
    faults.subscription = false
    t.mock.timers.tick(500)
    await setImmediate()
    assert.doesNotMatch(JSON.stringify(await owner.invoke('sidebar')), /retrying/)
  }
  assert.deepEqual(
    effects.filter((x) => x.startsWith('topic_')),
    ['topic_subscribe', 'topic_subscribe', 'topic_unsubscribe', 'topic_unsubscribe'],
  )
})

test('a delayed old writer cannot turn wake back on after a newer owner turned it off', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { storage, faults } = fixture(t)
  const older = new DeliverySettings(storage, '/repo', id, () => undefined)
  const newer = new DeliverySettings(storage, '/repo', id, () => undefined)
  await older.edit(() => ({ wake: false, topics: [] }))
  faults.write = true
  await assert.rejects(older.edit(() => ({ wake: true, topics: [] })))
  faults.write = false
  await newer.edit(() => ({ wake: false, topics: ['current'] }))
  t.mock.timers.tick(500)
  await setImmediate()
  const latest = new DeliverySettings(storage, '/repo', id, () => undefined)
  assert.deepEqual(await latest.read(), { wake: false, topics: ['current'] })
  await older.edit((choice) => ({ ...choice, topics: [...choice.topics, 'another'] }))
  assert.deepEqual(await older.read(), { wake: false, topics: ['current', 'another'] })
})

test('a retry that fires during another restore cannot strand a failed subscription', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, faults } = fixture(t)
  const first = await run()
  await first.topic(true)
  await first.close()
  const next = await run()
  const started = Promise.withResolvers<void>()
  const finish = Promise.withResolvers<void>()
  faults.block = async () => {
    started.resolve()
    await finish.promise
  }
  faults.subscription = true
  const connecting = next.invoke('connect')
  await started.promise
  await next.topic(true)
  t.mock.timers.tick(500)
  await setImmediate()
  finish.resolve()
  await connecting
  faults.subscription = false
  t.mock.timers.tick(1000)
  await setImmediate()
  assert.doesNotMatch(JSON.stringify(await next.invoke('sidebar')), /retrying/)
})

test('a write already in flight cannot revive wake after a newer run commits off', async (t) => {
  const { storage } = fixture(t)
  const old = new DeliverySettings(storage, '/repo', id, () => undefined)
  const current = new DeliverySettings(storage, '/repo', id, () => undefined)
  const hold = Promise.withResolvers<void>()
  const started = Promise.withResolvers<void>()
  const save = storage.set
  let first = true
  t.mock.method(storage, 'set', async (...args: Parameters<typeof save>) => {
    if (first) {
      first = false
      started.resolve()
      await hold.promise
    }
    await save(...args)
  })
  const pending = old.edit(() => ({ wake: true, topics: [] }))
  await started.promise
  await current.edit(() => ({ wake: false, topics: ['new'] }))
  hold.resolve()
  await pending
  const reloaded = new DeliverySettings(storage, '/repo', id, () => undefined)
  assert.deepEqual(await reloaded.read(), { wake: false, topics: ['new'] })
})

test('a late subscription reply cannot override the final unsubscribe', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, faults } = fixture(t)
  const owner = await run()
  await owner.invoke('connect')
  const hold = Promise.withResolvers<void>()
  const started = Promise.withResolvers<void>()
  faults.onSubscribe = async () => {
    started.resolve()
    await hold.promise
  }
  const subscribing = owner.topic(true)
  await started.promise
  await owner.topic(false)
  hold.resolve()
  await subscribing
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(owner.sessions.restoring(id, []), false)
})

test('a newer choice supersedes a pending write and closing cancels retries', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { storage, faults } = fixture(t)
  const settings = new DeliverySettings(storage, '/repo', id, () => assert.fail('stale retry'))
  faults.write = true
  await assert.rejects(settings.edit(() => ({ wake: true, topics: [] })))
  faults.write = false
  await settings.edit((previous) => ({ ...previous, wake: !previous.wake }))
  faults.write = true
  await assert.rejects(settings.edit(() => ({ wake: true, topics: [] })))
  settings.close()
  await assert.rejects(
    settings.edit(() => ({ wake: true, topics: [] })),
    /closed/,
  )
  t.mock.timers.tick(60000)
  await setImmediate()
  const next = new DeliverySettings(storage, '/repo', id, () => undefined)
  assert.deepEqual(await next.read(), { wake: false, topics: [] })
})

test('changed persistent consent revokes an older live grant before a turn', async (t) => {
  const { run } = fixture(t)
  const first = await run()
  await first.wake(true)
  assert.ok(first.sessions.grant(id))
  const second = await run()
  await second.wake(false)
  await assert.rejects(first.sessions.authorizeWake(id, signal), /wake is off/)
  assert.equal(first.sessions.grant(id), undefined)
})

test('an interrupted save reconciles the durable choice on the established connection', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { run, storage } = fixture(t)
  const instance = await run()
  await instance.invoke('connect')
  const before = Promise.withResolvers<void>()
  const after = Promise.withResolvers<void>()
  const set = storage.set
  t.mock.method(storage, 'set', async (...args: Parameters<typeof set>) => {
    before.resolve()
    await after.promise
    await set(...args)
  })
  const cancel = new AbortController()
  const waiting = instance.sessions.call(
    id,
    'topic_subscribe',
    { topic: 'cancelled' },
    cancel.signal,
  )
  await before.promise
  cancel.abort()
  after.resolve()
  await assert.rejects(waiting, { name: 'AbortError' })
  assert.match(JSON.stringify(await instance.invoke('sidebar')), /retrying/)
  t.mock.timers.tick(500)
  await setImmediate()
  assert.doesNotMatch(JSON.stringify(await instance.invoke('sidebar')), /retrying/)
})
