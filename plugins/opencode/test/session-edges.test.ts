import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { setImmediate } from 'node:timers/promises'
import type { Args, Hub } from '../src/hub.ts'
import { Notices } from '../src/notices.ts'
import { Refusal, Sessions, type Host } from '../src/sessions.ts'

const id = 'ses_edges'
const signal = new AbortController().signal

function fixture(t: TestContext) {
  const calls: { name: string; args: Args }[] = []
  const permissions: string[] = []
  const watches: { revoke: () => void; stops: number }[] = []
  const closed: number[] = []
  const state = { root: '/repo', opened: 0 }
  const hub: { -readonly [K in keyof Hub as Exclude<K, 'close'>]: Hub[K] } = {
    notices: new Notices(),
    checkpoint: async () => 0,
    async call(name, args) {
      calls.push({ name, args })
      return { content: [{ type: 'text', text: 'pong' }] }
    },
  }
  const host: Host = {
    verify: async () => state.root,
    async authorize(_, operation) {
      permissions.push(operation)
    },
    monitor(_, revoke) {
      const watch = { revoke, stops: 0 }
      watches.push(watch)
      return () => {
        watch.stops++
      }
    },
    async connect() {
      const generation = ++state.opened
      return {
        ...hub,
        connectionID: String(generation),
        async close() {
          closed.push(generation)
        },
      }
    },
  }
  const sessions = new Sessions(host)
  t.after(() => sessions.close())
  const call = (name: string, args: Args = {}) => sessions.call(id, name, args, signal)
  return { sessions, call, calls, permissions, watches, closed, state, host, hub }
}

test('invalid sessions, activation options and applet operations never prompt or connect', async (t) => {
  const { sessions, call, permissions, state } = fixture(t)
  await assert.rejects(sessions.call('bad', 'ping', {}, signal), /Inactive/)
  await assert.rejects(call('status', { repo: '/other' }), /active checkout/)
  await assert.rejects(call('enablement', { action: 'reset' }), /enable or disable/)
  await assert.rejects(call('enablement', { action: 'enable', scope: 'all' }), /local or project/)
  await assert.rejects(call('callback_register'), /applet/)
  await assert.rejects(call('service_register'), /applet/)
  await assert.rejects(call('scene_show', { frame_end_action: 'owner' }), /applet/)
  await sessions.close()
  await assert.rejects(call('ping'), /Inactive/)
  assert.deepEqual(permissions, [])
  assert.equal(state.opened, 0)
})

test('explicit identification fills missing fields from the same owner as the handshake', async (t) => {
  const { call, calls, sessions, permissions } = fixture(t)
  await call('session_identify', { agent: 'opencode' })
  assert.deepEqual(permissions, ['session_identify'])
  assert.equal(calls.length, 2)
  assert.deepEqual(calls[1], calls[0])
  assert.equal(calls[1]?.args.name, sessions.label(id))
  assert.equal(calls[1]?.args.repo, '/repo')
})

for (const operation of ['ping', 'enablement']) {
  for (const stage of ['authorization', 'connection']) {
    test(`${operation} stops when the checkout changes during ${stage}`, async (t) => {
      const { host, state, call, calls, closed, watches } = fixture(t)
      if (stage === 'authorization') {
        host.authorize = async () => {
          state.root = '/moved'
        }
      } else {
        const connect = host.connect
        host.connect = async (identity) => {
          state.root = '/moved'
          return connect(identity)
        }
      }
      const args = operation === 'enablement' ? { action: 'enable' } : {}
      await assert.rejects(call(operation, args), new RegExp(`changed during ${stage}`))
      assert.deepEqual(
        calls.map((c) => c.name),
        stage === 'connection' && operation === 'ping' ? ['session_identify'] : [],
      )
      assert.equal(closed.length, stage === 'connection' ? 1 : 0)
      assert.deepEqual(
        watches.map((w) => w.stops),
        operation === 'ping' ? [1] : [],
      )
    })
  }
}

test('a second activation change cannot release the first request’s checkout lock', async (t) => {
  const { call, sessions, hub, permissions } = fixture(t)
  const entered = Promise.withResolvers<void>()
  const finish = Promise.withResolvers<void>()
  hub.call = async (name) => {
    if (name === 'enablement') {
      entered.resolve()
      await finish.promise
    }
    return { content: [] }
  }
  const first = call('enablement', { action: 'enable' })
  await entered.promise
  try {
    await assert.rejects(
      call('enablement', { action: 'disable', scope: 'project' }),
      /already changing/,
    )
    await assert.rejects(call('ping'), /activation is changing/)
    await assert.rejects(sessions.wake(id, true, signal), /checkout changed/)
    assert.deepEqual(permissions, ['enablement enable local', 'enablement disable project'])
  } finally {
    finish.resolve()
    await first
  }
  await call('ping')
})

test('a failed identity handshake closes the Hub and releases the watch before retry', async (t) => {
  const { hub, call, closed, watches, sessions } = fixture(t)
  const normal = hub.call
  hub.call = async () => ({ isError: true, content: [] })
  await assert.rejects(call('ping'), /could not identify/)
  assert.equal(sessions.label(id), undefined)
  assert.deepEqual(closed, [1])
  assert.equal(watches[0]?.stops, 1)
  hub.call = normal
  await call('ping')
  assert.equal(sessions.connection(id), '2')
  assert.equal(watches[1]?.stops, 0)
})

test('a late watch or inbox event from a moved checkout cannot affect its replacement', async (t) => {
  const { call, hub, state, watches, sessions, closed } = fixture(t)
  const events: string[] = []
  sessions.onInbox(async (session) => {
    events.push(session)
  })
  await call('topic_subscribe')
  const old = hub.notices
  old?.accept({ kind: 'inbox', revision: 1, pending: true })
  state.root = '/moved'
  await assert.rejects(call('ping'), /fresh Lux session/)
  assert.deepEqual(events, [id, id])
  hub.notices = new Notices()
  await call('topic_subscribe')
  watches[0]?.revoke()
  old?.accept({ kind: 'inbox', revision: 2, pending: true })
  assert.deepEqual(events, [id, id])
  assert.equal(sessions.connection(id), '2')
  watches[1]?.revoke()
  await setImmediate()
  assert.equal(sessions.connection(id), undefined)
  assert.deepEqual(closed, [1, 2])
  assert.deepEqual(
    watches.map((w) => w.stops),
    [1, 1],
  )
})

test('policy polling revokes a blocked receive on read failure and stops after cleanup', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { host, hub, call, closed, watches } = fixture(t)
  let checks = 0
  host.active = async () => {
    if (++checks === 1) {
      return true
    }
    throw Error('unreadable marker')
  }
  const waiting = Promise.withResolvers<void>()
  hub.call = async (name, _, cancel) => {
    if (name === 'topic_recv') {
      waiting.resolve()
      await new Promise<void>((resolve) =>
        cancel.addEventListener('abort', () => resolve(), { once: true }),
      )
    }
    return { content: [] }
  }
  const cancelled = assert.rejects(call('topic_recv'), { name: 'AbortError' })
  await waiting.promise
  t.mock.timers.tick(1000)
  await setImmediate()
  assert.equal(watches[0]?.stops, 0)
  t.mock.timers.tick(1000)
  await cancelled
  await setImmediate()
  t.mock.timers.tick(5000)
  assert.equal(checks, 2)
  assert.deepEqual(closed, [1])
  assert.equal(watches[0]?.stops, 1)
})

test('toggling off during approval withdraws the request and releases its only watch', async (t) => {
  const { host, sessions, watches, state } = fixture(t)
  const prompt = Promise.withResolvers<AbortSignal>()
  const answer = Promise.withResolvers<void>()
  host.authorize = async (_, __, cancel) => {
    prompt.resolve(cancel)
    await answer.promise
  }
  const request = sessions.wake(id, true, signal)
  const pending = await prompt.promise
  assert.equal(await sessions.wake(id, 'toggle', signal), false)
  assert.equal(pending.aborted, true)
  answer.resolve()
  await assert.rejects(request, { name: 'AbortError' })
  assert.equal(await sessions.wake(id, undefined, signal), false)
  assert.equal(watches[0]?.stops, 1)
  assert.equal(state.opened, 0)
})

test('wake needs both notifications and a checkpoint on a newly opened connection', async (t) => {
  const { hub, sessions } = fixture(t)
  delete hub.notices
  await assert.rejects(sessions.wake(id, true, signal), /does not support wake/)
  await sessions.remove(id)
  hub.notices = new Notices()
  delete hub.checkpoint
  await assert.rejects(sessions.wake(id, true, signal), /cannot confirm new input/)
  assert.equal(sessions.grant(id), undefined)
})

test('a checkout move while granting wake prevents even a checkpoint request', async (t) => {
  const { hub, host, state, sessions, call } = fixture(t)
  let checkpoints = 0
  hub.checkpoint = async () => ++checkpoints
  await call('ping')
  host.authorize = async () => {
    state.root = '/other'
  }
  await assert.rejects(sessions.wake(id, true, signal), /disconnected/)
  assert.equal(checkpoints, 0)
  assert.equal(sessions.grant(id), undefined)
})

test('input arriving after the Hub checkpoint but before its reply triggers delivery once', async (t) => {
  const { hub, call, sessions, host } = fixture(t)
  const deliveries: string[] = []
  sessions.onDelivery((session) => deliveries.push(session))
  hub.checkpoint = async () => {
    hub.notices?.accept({ kind: 'inbox', revision: 2, pending: true })
    return 1
  }
  await call('menu_set')
  await sessions.wake(id, true, signal)
  assert.deepEqual(deliveries, [id])
  assert.equal(sessions.grant(id)?.revision, 2)
  host.verify = async () => {
    throw new Refusal('archived')
  }
  assert.equal(await sessions.pending(id), false)
  const grant = sessions.grant(id)
  await sessions.remove(id)
  assert.equal(grant?.signal.aborted, true)
})

test('listener loss during checkpoint blocks consent until an explicit reconnect', async (t) => {
  const { sessions, hub, permissions, closed } = fixture(t)
  const loss = new AbortController()
  hub.lost = loss.signal
  hub.checkpoint = async () => {
    loss.abort()
    return 0
  }
  await assert.rejects(sessions.wake(id, true, signal), /session changed/)
  await assert.rejects(sessions.wake(id, true, signal), /disconnected/)
  assert.deepEqual(permissions, ['wake', 'ping'])
  assert.equal(sessions.grant(id), undefined)
  const next = new AbortController()
  hub.lost = next.signal
  hub.checkpoint = async () => 0
  assert.equal((await sessions.connect(id, signal)).status, 'connected')
  assert.deepEqual(closed, [1])
  await sessions.wake(id, true, signal)
  const grant = sessions.grant(id)
  next.abort()
  assert.equal(grant?.signal.aborted, true)
  assert.equal(sessions.grant(id), undefined)
  assert.equal((await sessions.sidebar(id)).status, 'disconnected')
})
