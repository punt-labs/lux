import assert from 'node:assert/strict'
import { syncBuiltinESMExports } from 'node:module'
import test, { type TestContext } from 'node:test'
import { setImmediate } from 'node:timers/promises'
import type { Plugin } from '@opencode/plugin'
import { Notices } from '../src/notices.ts'
import { Sessions } from '../src/sessions.ts'
import { delivery } from '../src/wake.ts'

const id = 'ses_edges'
const signal = new AbortController().signal

async function fixture(t: TestContext, key: string | null = 'owner') {
  // Refresh the named timers/promises import used by delivery, including on teardown.
  t.mock.timers.enable({ apis: ['setTimeout'] })
  syncBuiltinESMExports()
  t.after(() => {
    t.mock.timers.reset()
    syncBuiltinESMExports()
  })
  const advance = async (ms: number) => {
    t.mock.timers.tick(ms)
    await setImmediate()
  }
  const notices = new Notices()
  const turns: { sessionID: string; resume: boolean; delivery: string; text: string }[] = []
  const permissions: string[] = []
  const reads: AbortSignal[] = []
  const state = {
    busy: 1 as number | undefined,
    idle: 2 as number | undefined,
    outcome: 'succeeded' as string | undefined,
    archived: undefined as number | undefined,
    parentID: undefined as string | undefined,
    error: false,
    checks: 0,
    beforeReply: async () => {},
  }
  const ctx = {
    location: { directory: '/repo', project: { id: 'project' } },
    permission: { list: async () => [] },
    session: {
      form: { list: async () => [] },
      async get() {
        state.checks++
        return {
          id,
          projectID: 'project',
          parentID: state.parentID,
          location: { directory: '/repo' },
          time: { busy: state.busy, idle: state.idle, archived: state.archived },
          outcome: state.outcome,
        }
      },
      async synthetic(turn: (typeof turns)[number]) {
        turns.push(turn)
      },
    },
  } as unknown as Plugin.Context
  const sessions = new Sessions({
    verify: async () => '/repo',
    async authorize(_, operation, __, manager) {
      permissions.push(`${manager ? 'manager' : 'agent'}:${operation}`)
    },
    connect: async () => ({
      connectionID: key ?? undefined,
      notices,
      checkpoint: async () => 0,
      async close() {
        notices.close()
      },
      async call(name, args, cancel) {
        if (name !== 'session_ls') {
          return { content: [] }
        }
        assert.deepEqual(args, { own_only: true })
        reads.push(cancel)
        await state.beforeReply()
        return {
          content: [],
          isError: state.error,
          structuredContent: { clients: [{ connection_id: 'owner', inbox_depth: 1 }] },
        }
      },
    }),
  })
  t.after(() => sessions.close())
  await sessions.call(id, 'topic_subscribe', { topic: 'answers' }, signal)
  await sessions.wake(id, true, signal)
  permissions.length = 0
  const notify = delivery(ctx, sessions)
  sessions.onDelivery(notify)
  const arrive = (revision: number) => notices.accept({ kind: 'inbox', pending: true, revision })
  return { state, turns, reads, permissions, sessions, arrive, advance, notify }
}

test('a newer revision cancels a stalled roster read and queues only the new turn', async (t) => {
  const { state, turns, reads, arrive, advance } = await fixture(t)
  const release = Promise.withResolvers<void>()
  state.beforeReply = () => release.promise
  arrive(1)
  await advance(100)
  assert.equal(reads[0]?.aborted, false)
  state.beforeReply = async () => {}
  arrive(2)
  assert.equal(reads[0]?.aborted, true)
  await advance(100)
  assert.equal(turns.length, 1)
  release.resolve()
  await advance(2000)
  assert.equal(reads.length, 2)
  assert.equal(turns.length, 1)
  assert.equal(turns[0]?.sessionID, id)
  assert.equal(turns[0]?.delivery, 'queue')
  assert.equal(turns[0]?.resume, true)
})

test('delivery waits for idle and reauthorizes when a turn completes during the roster read', async (t) => {
  const { state, turns, permissions, arrive, advance } = await fixture(t)
  state.busy = 3
  arrive(1)
  await advance(100)
  assert.deepEqual(permissions, [])
  state.idle = 4
  state.beforeReply = async () => {
    state.busy = 5
    state.idle = 6
  }
  await advance(2000)
  assert.equal(turns.length, 0)
  const expected = ['manager:wake', 'manager:topic_recv', 'manager:session_ls']
  assert.deepEqual(permissions, expected)
  await advance(2000)
  assert.deepEqual(permissions, [...expected, ...expected])
  assert.equal(turns.length, 1)
})

test('revoking consent during a roster read prevents a late successful reply from waking', async (t) => {
  const { state, sessions, reads, turns, arrive, advance, notify } = await fixture(t)
  const release = Promise.withResolvers<void>()
  state.beforeReply = () => release.promise
  arrive(1)
  await advance(100)
  await sessions.wake(id, false, signal)
  assert.equal(reads[0]?.aborted, true)
  release.resolve()
  notify(id)
  await advance(2000)
  assert.equal(reads.length, 1)
  assert.equal(turns.length, 0)
})

test('a newer hint invalidates the roster reply even when its delivery callback is delayed', async (t) => {
  const { state, sessions, turns, arrive, advance, notify } = await fixture(t)
  state.beforeReply = async () => {
    sessions.onDelivery(() => {})
    arrive(2)
  }
  arrive(1)
  await advance(100)
  assert.equal(state.checks, 2)
  assert.equal(turns.length, 0)
  notify(id)
  await advance(100)
  assert.equal(turns.length, 1)
})

test('a roster error cannot authorize a turn even with a nonempty inbox in the reply', async (t) => {
  const { state, turns, reads, arrive, advance } = await fixture(t)
  state.error = true
  arrive(1)
  await advance(100)
  assert.equal(reads.length, 1)
  assert.equal(turns.length, 0)
})

test('without a connection key delivery never queries the shared roster', async (t) => {
  const { permissions, arrive, advance, turns } = await fixture(t, null)
  arrive(1)
  await advance(100)
  assert.deepEqual(permissions, [])
  assert.equal(turns.length, 0)
})

for (const [condition, changes] of [
  ['a child session', { parentID: 'ses_parent' }],
  ['an archived session', { archived: 3 }],
  ['a failed turn', { outcome: 'failed' }],
  ['incomplete timing data', { busy: undefined }],
] as const) {
  test(`delivery stops before authorization for ${condition}`, async (t) => {
    const { state, turns, permissions, arrive, advance } = await fixture(t)
    Object.assign(state, changes)
    arrive(1)
    await advance(100)
    await advance(2000)
    assert.equal(state.checks, 1)
    assert.deepEqual(permissions, [])
    assert.equal(turns.length, 0)
  })
}

test('a fresh top-level session can receive its first turn before any timing data exists', async (t) => {
  const { state, turns, arrive, advance } = await fixture(t)
  state.busy = state.idle = state.outcome = undefined
  arrive(1)
  await advance(100)
  assert.equal(turns.length, 1)
})
