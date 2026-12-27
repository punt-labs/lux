import test from 'node:test'
import assert from 'node:assert/strict'
import { dispatch } from '../src/bridge.ts'
import { endpoint, type Hub } from '../src/hub.ts'
import { Sessions, menuTitle, type Host } from '../src/sessions.ts'
import { Notices } from '../src/notices.ts'

for (const operation of ['topic_subscribe', 'menu_set']) {
  test(`cancelling the ${operation} response preserves later readiness`, async () => {
    const notices = new Notices()
    const { sessions, invoke, cancel } = fixture({
      connect: async () => ({
        notices,
        async close() {},
        async call(name) {
          if (name === operation) {
            cancel.abort()
          }
          return { content: [] }
        },
      }),
    })
    const seen: string[] = []
    sessions.onInbox(async (id) => {
      seen.push(id)
    })
    try {
      await assert.rejects(invoke('ses_A', operation), { name: 'AbortError' })
      notices.accept({ kind: 'inbox', pending: true, revision: 1 })
      assert.deepEqual(seen, ['ses_A'])
      assert.equal(await sessions.pending('ses_A'), true)
    } finally {
      await sessions.close()
    }
  })
}

function fixture(overrides: Partial<Host> = {}) {
  const records: string[] = []
  let count = 0
  const sessions = new Sessions({
    verify: async () => '/repo',
    authorize: async () => {},
    connect: async () => {
      const generation = ++count
      return {
        async call(name, args) {
          records.push(`${generation}:${name}`)
          if (name === 'session_identify') {
            assert.equal(args.agent, 'opencode')
            assert.equal(args.repo, '/repo')
          }
          return { content: [], structuredContent: { generation } }
        },
        async close() {
          records.push(`${generation}:close`)
        },
      }
    },
    ...overrides,
  })
  const cancel = new AbortController()
  const invoke = (id = 'ses_A', name = 'ping', args = {}) =>
    sessions.call(id, name, args, cancel.signal)
  return { sessions, records, invoke, cancel }
}

test('project labels preserve Unicode, bound long titles and remove invisible menu syntax', () => {
  assert.equal(menuTitle('  \n\u0000\u202e '), 'OpenCode')
  assert.equal(menuTitle('  Fix\n  bug ##12\t'), 'OpenCode · Fix bug ##12')
  const emoji = '🧑‍💻'
  assert.equal(menuTitle('a'.repeat(47) + emoji + 'b'), `OpenCode · ${'a'.repeat(47)}${emoji}…`)
})

test('renaming retains the owner and cannot create or revive a connection', async (t) => {
  const calls: Record<string, unknown>[] = []
  const { sessions, invoke } = fixture({
    verify: async (_, __, title) => {
      title?.('Review')
      return '/repo'
    },
    connect: async () => ({
      async close() {},
      async call(name, args) {
        if (name === 'session_identify') {
          calls.push(args)
        }
        return { content: [] }
      },
    }),
  })
  t.after(() => sessions.close())
  await sessions.renamed('ses_A', 'Idle')
  await invoke()
  const owner = sessions.label('ses_A')
  await Promise.all([sessions.renamed('ses_A', 'First'), sessions.renamed('ses_A', 'Last')])
  assert.equal(sessions.label('ses_A'), owner)
  await assert.rejects(invoke('ses_A', 'session_identify', { friendly: 'Forged' }), /manages/)
  await sessions.remove('ses_A')
  await sessions.renamed('ses_A', 'Late')
  assert.deepEqual(
    calls.map((c) => c.friendly),
    ['OpenCode · Review', 'OpenCode · First', 'OpenCode · Last'],
  )
  assert.ok(calls.every((c) => c.name === owner))
})

test('a delayed explicit identification cannot overwrite a newer menu title', async (t) => {
  const started = Promise.withResolvers<void>()
  const finish = Promise.withResolvers<void>()
  const titles: unknown[] = []
  const { sessions, invoke } = fixture({
    connect: async () => ({
      async close() {},
      async call(name, args) {
        if (name === 'session_identify') {
          if (titles.length === 1 && args.friendly === 'OpenCode') {
            started.resolve()
            await finish.promise
          }
          titles.push(args.friendly)
        }
        return { content: [] }
      },
    }),
  })
  t.after(() => sessions.close())
  await invoke()
  const pending = invoke('ses_A', 'session_identify')
  await started.promise
  const rename = sessions.renamed('ses_A', 'Latest')
  await new Promise((resolve) => setImmediate(resolve))
  finish.resolve()
  await Promise.all([pending, rename])
  assert.equal(titles.at(-1), 'OpenCode · Latest')
})

test('a pending wake request cannot survive checkout disable and re-enable', async () => {
  const started = Promise.withResolvers<void>()
  const release = Promise.withResolvers<void>()
  let active = true
  const { sessions, invoke, cancel } = fixture({
    active: async () => active,
    authorize: async (_, name) => {
      if (name === 'wake') {
        started.resolve()
        await release.promise
      }
    },
    connect: async () => ({
      notices: new Notices(),
      checkpoint: async () => 0,
      async close() {},
      async call(name, args) {
        if (name === 'enablement') {
          active = args.action === 'enable'
        }
        return {
          content: [{ type: 'text', text: `Lux repo integration: ${active ? 'enabled' : 'off'}` }],
        }
      },
    }),
  })
  try {
    const request = sessions.wake('ses_A', true, cancel.signal)
    await started.promise
    await invoke('ses_B', 'enablement', { action: 'disable' })
    await invoke('ses_B', 'enablement', { action: 'enable' })
    release.resolve()
    await assert.rejects(request)
    assert.equal(sessions.grant('ses_A'), undefined)
  } finally {
    await sessions.close()
  }
})

test('a notice held on the socket before consent cannot wake after consent', async () => {
  const notices = new Notices()
  const { sessions, invoke, cancel } = fixture({
    connect: async () => ({
      notices,
      checkpoint: async () => 1,
      async close() {},
      async call() {
        return { content: [] }
      },
    }),
  })
  const revisions: number[] = []
  sessions.onDelivery((id) => {
    const revision = sessions.grant(id)?.revision
    if (revision) {
      revisions.push(revision)
    }
  })
  try {
    await invoke('ses_A', 'topic_subscribe')
    await sessions.wake('ses_A', true, cancel.signal)
    notices.accept({ kind: 'inbox', revision: 1, pending: true })
    assert.deepEqual(revisions, [])
    assert.equal(await sessions.pending('ses_A'), true)
    notices.accept({ kind: 'inbox', revision: 2, pending: false })
    notices.accept({ kind: 'inbox', revision: 3, pending: true })
    assert.deepEqual(revisions, [3])
  } finally {
    await sessions.close()
  }
})

test('a stalled sidebar cannot postpone delivery or apply consent retroactively', async () => {
  const notices = new Notices()
  const gate = Promise.withResolvers<void>()
  const { sessions, invoke, cancel } = fixture({
    connect: async () => ({
      notices,
      checkpoint: async () => notices.revision,
      async close() {},
      async call() {
        return { content: [] }
      },
    }),
  })
  const revisions: number[] = []
  sessions.onDelivery((id) => {
    revisions.push(sessions.grant(id)!.revision)
  })
  sessions.onInbox(() => gate.promise)
  try {
    await invoke('ses_A', 'topic_subscribe')
    notices.accept({ kind: 'inbox', revision: 1, pending: true })
    await sessions.wake('ses_A', true, cancel.signal)
    assert.deepEqual(revisions, [])
    notices.accept({ kind: 'inbox', revision: 2, pending: false })
    notices.accept({ kind: 'inbox', revision: 3, pending: true })
    assert.deepEqual(revisions, [0, 3])
    await sessions.wake('ses_A', false, cancel.signal)
    notices.accept({ kind: 'inbox', revision: 4, pending: false })
    notices.accept({ kind: 'inbox', revision: 5, pending: true })
    await sessions.wake('ses_A', true, cancel.signal)
    gate.resolve()
    await new Promise((resolve) => setImmediate(resolve))
    assert.deepEqual(revisions, [0, 3])
  } finally {
    gate.resolve()
    await sessions.close()
  }
})

test('a failed notification does not drop subsequent invalidations', async () => {
  const notices = new Notices()
  const gate = Promise.withResolvers<void>()
  const { sessions, invoke } = fixture({
    connect: async () => ({
      notices,
      async close() {},
      async call() {
        return { content: [] }
      },
    }),
  })
  let calls = 0
  sessions.onInbox(async () => {
    if (++calls === 1) {
      await gate.promise
    }
  })
  try {
    await invoke('ses_A', 'topic_subscribe')
    notices.accept({ kind: 'inbox', revision: 1, pending: true })
    notices.accept({ kind: 'inbox', revision: 2, pending: false })
    gate.reject(Error('lost'))
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(calls, 2)
  } finally {
    await sessions.close()
  }
})

test('legacy Hub reports missing wake support without asking for permissions', async () => {
  const requests: string[] = []
  const { sessions, invoke, cancel } = fixture({
    authorize: async (_, name) => {
      requests.push(name)
    },
  })
  try {
    await invoke()
    await assert.rejects(
      sessions.wake('ses_A', true, cancel.signal),
      /running Lux Hub does not support wake/,
    )
    assert.deepEqual(requests, ['ping'])
    assert.equal(sessions.grant('ses_A'), undefined)
  } finally {
    await sessions.close()
  }
})

test('wake checks delivery permissions without reading the roster or consuming input', async () => {
  const requests: string[] = []
  const operations: string[] = []
  const { sessions, invoke, cancel } = fixture({
    authorize: async (_, name) => {
      requests.push(name)
    },
    connect: async () => ({
      notices: new Notices(),
      checkpoint: async () => 0,
      async close() {},
      async call(name) {
        operations.push(name)
        return { content: [] }
      },
    }),
  })
  try {
    await invoke()
    assert.equal(await sessions.wake('ses_A', 'toggle', cancel.signal), true)
    assert.equal(await sessions.wake('ses_A', 'toggle', cancel.signal), false)
    assert.deepEqual(requests, ['ping', 'wake', 'topic_recv', 'session_ls'])
    assert.deepEqual(operations, ['session_identify', 'ping'])
  } finally {
    await sessions.close()
  }
})

test('two concurrent calls share one private owner; a fork has its own generation', async () => {
  const { invoke, records, sessions } = fixture()
  const ids = async (...names: string[]) =>
    Promise.all(names.map(async (name) => (await invoke(name)).structuredContent?.generation))
  assert.deepEqual(await ids('ses_A', 'ses_A', 'ses_fork'), [1, 1, 2])
  await sessions.remove('ses_A')
  await sessions.remove('ses_A')
  assert.deepEqual(await ids('ses_A', 'ses_fork'), [3, 2])
  await sessions.close()
  assert.deepEqual(records.filter((line) => line.endsWith('close')).sort(), [
    '1:close',
    '2:close',
    '3:close',
  ])
  await assert.rejects(invoke(), /Inactive/)
})

test('reject absent metadata, argument spoofing and unknown operations before dispatch', async () => {
  const { sessions, records, cancel } = fixture()
  const catalog = { tools: [{ name: 'ping', inputSchema: { type: 'object' as const } }] }
  for (const params of [
    { name: 'ping', arguments: { sessionID: 'ses_A' } },
    { name: 'ping', _meta: { 'ai.opencode/sessionID': '' } },
    { name: 'unlisted', _meta: { 'ai.opencode/sessionID': 'ses_A' } },
  ]) {
    const result = await dispatch(
      { jsonrpc: '2.0', id: 1, method: 'tools/call', params },
      catalog,
      sessions,
      cancel.signal,
    )
    assert.ok('result' in result && result.result.isError)
  }
  assert.deepEqual(records, [])
})

test('a conversation archived while awaiting approval cannot revive or evict a replacement', async () => {
  const approval = Promise.withResolvers<void>()
  const started = Promise.withResolvers<void>()
  let once = true
  const { sessions, records, invoke } = fixture({
    authorize: async () => {
      if (once) {
        once = false
        started.resolve()
        await approval.promise
      }
    },
  })
  const pending = invoke()
  await started.promise
  await sessions.remove('ses_A')
  await invoke()
  approval.resolve()
  await assert.rejects(pending)
  await invoke()
  assert.deepEqual(records, ['1:session_identify', '1:ping', '1:ping'])
  await sessions.close()
})

test('moving during handshake closes the stale connection without identifying it', async () => {
  const opening = Promise.withResolvers<Hub>()
  const started = Promise.withResolvers<void>()
  const { sessions, invoke } = fixture({
    connect: () => {
      started.resolve()
      return opening.promise
    },
  })
  const pending = invoke()
  await started.promise
  const removed = sessions.remove('ses_A')
  let closed = 0
  opening.resolve({
    call: async () => assert.fail('stale dispatch'),
    close: async () => {
      closed++
    },
  })
  await assert.rejects(pending)
  await removed
  assert.equal(closed, 1)
})

test('denial, foreign identities and composed frame IDs cannot reach the Hub', async () => {
  const { invoke, records } = fixture({
    authorize: async (_, name) => {
      if (name === 'display_screenshot') {
        throw Error('denied')
      }
    },
  })
  await assert.rejects(invoke('ses_A', 'display_screenshot'), /denied/)
  await assert.rejects(invoke('ses_A', 'status', { repo: '/elsewhere' }))
  await assert.rejects(invoke('ses_A', 'session_identify', { agent: 'claude' }))
  await assert.rejects(invoke('ses_A', 'frame_end', { frame_id: 'sibling\x1fframe' }))
  assert.deepEqual(records, [])
})

test('deny alternate origins, redirects via query and shared session keys', () => {
  for (const url of [
    'https://example.org/mcp',
    'http://localhost/mcp?session_key=shared',
    'http://user@localhost/mcp',
  ]) {
    assert.throws(() => endpoint(url))
  }
})

test('disable requests are scoped, marker-only and terminate live sessions', async () => {
  const calls: unknown[] = []
  const { invoke } = fixture({
    connect: async () => ({
      async call(name, args) {
        calls.push([name, args])
        return { content: [{ type: 'text', text: 'Lux repo integration: off' }] }
      },
      async close() {
        calls.push('closed')
      },
    }),
  })
  await invoke()
  await invoke('ses_A', 'enablement', { action: 'disable', integration: 'claude' })
  assert.deepEqual(calls.slice(2), [
    ['enablement', { action: 'disable', repo: '/repo', integration: 'opencode', scope: 'local' }],
    'closed',
    'closed',
  ])
})

test('disabling one checkout cannot revoke a sibling in another root', async () => {
  const { invoke, sessions } = fixture({
    verify: async (id) => (id === 'ses_B' ? '/linked' : '/repo'),
    connect: (() => {
      let serial = 0
      return async () => {
        const generation = ++serial
        return {
          async call() {
            return {
              content: [{ type: 'text' as const, text: 'Lux repo integration: off' }],
              structuredContent: { generation },
            }
          },
          async close() {},
        }
      }
    })(),
  })
  const original = await invoke('ses_B')
  await invoke('ses_A', 'enablement', { action: 'disable' })
  assert.deepEqual(await invoke('ses_B'), original)
  await sessions.close()
})

for (const isError of [true, false]) {
  test(`a failed disable (isError=${isError}) retains the session`, async () => {
    let count = 0
    const failure = {
      content: [{ type: 'text' as const, text: 'error: Personal path must be ignored' }],
      isError,
    }
    const { invoke, sessions } = fixture({
      connect: async () => {
        const generation = ++count
        return {
          async call(name) {
            return name === 'enablement'
              ? failure
              : { content: [], structuredContent: { generation } }
          },
          async close() {},
        }
      },
    })
    const original = await invoke()
    assert.deepEqual(await invoke('ses_A', 'enablement', { action: 'disable' }), failure)
    assert.deepEqual(await invoke(), original)
    await sessions.close()
  })
}

test('project activation cannot erase or set explicit opt-out policy', async () => {
  const { records, invoke } = fixture()
  await assert.rejects(
    invoke('ses_A', 'enablement', { action: 'enable', scope: 'project', clear_opt_out: true }),
  )
  await assert.rejects(
    invoke('ses_A', 'enablement', { action: 'disable', scope: 'project', opt_out: true }),
  )
  assert.deepEqual(records, [])
})

test('first permission outstanding at external disable cannot authorize after re-enable', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const asked = Promise.withResolvers<void>()
  const reply = Promise.withResolvers<void>()
  let enabled = true
  const { invoke, records, sessions } = fixture({
    active: async () => enabled,
    authorize: async () => {
      asked.resolve()
      await reply.promise
    },
  })
  const pending = invoke()
  await asked.promise
  enabled = false
  t.mock.timers.tick(1500)
  await new Promise((resolve) => setImmediate(resolve))
  enabled = true
  reply.resolve()
  await assert.rejects(pending)
  assert.deepEqual(records, [])
  await sessions.close()
})

test('late off response cannot retire a fresh generation in the same checkout', async () => {
  const reply = Promise.withResolvers<void>()
  const waiting = Promise.withResolvers<void>()
  let last = 0
  const { sessions, invoke } = fixture({
    connect: async () => {
      const generation = ++last
      return {
        async call(name) {
          if (name === 'status') {
            waiting.resolve()
            await reply.promise
            return { content: [{ type: 'text' as const, text: 'Lux repo integration: off' }] }
          }
          return { content: [], structuredContent: { generation } }
        },
        async close() {},
      }
    },
  })
  const pending = invoke('ses_A', 'status')
  await waiting.promise
  const original = await invoke('ses_B')
  reply.resolve()
  await pending
  assert.deepEqual(await invoke('ses_B'), original)
  await sessions.close()
})

test('a cancelled failed handshake does not poison the next call', async () => {
  const opening = Promise.withResolvers<Hub>()
  const started = Promise.withResolvers<void>()
  let attempts = 0
  const { sessions, invoke, cancel } = fixture({
    connect: async () => {
      if (++attempts === 1) {
        started.resolve()
        return opening.promise
      }
      return {
        async call() {
          return { content: [] }
        },
        async close() {},
      }
    },
  })
  const pending = invoke()
  await started.promise
  cancel.abort()
  opening.reject(Error('Connection failed'))
  await assert.rejects(pending)
  await sessions.call('ses_A', 'ping', {}, new AbortController().signal)
  assert.equal(attempts, 2)
  await sessions.close()
})

test('the next authorization still has a policy watch after cancellation', async () => {
  let watching = false
  const { sessions, invoke, cancel } = fixture({
    monitor: () => {
      watching = true
      return () => {
        watching = false
      }
    },
    authorize: async (_, __, signal) => {
      assert.equal(watching, true)
      cancel.abort()
      signal.throwIfAborted()
    },
  })
  await assert.rejects(invoke())
  assert.equal(watching, false)
  await sessions.call('ses_A', 'ping', {}, new AbortController().signal)
  await sessions.close()
  assert.equal(watching, false)
})

test('only the last cancelled waiter retires a new opening', async () => {
  for (const sibling of [false, true]) {
    const ready = Promise.withResolvers<Hub>()
    const started = Promise.withResolvers<void>()
    const calls: string[] = []
    const { invoke, cancel, sessions } = fixture({
      connect: () => {
        started.resolve()
        return ready.promise
      },
    })
    const first = invoke()
    await started.promise
    const second = sibling && sessions.call('ses_A', 'ping', {}, new AbortController().signal)
    await new Promise((resolve) => setImmediate(resolve))
    cancel.abort()
    ready.resolve({
      async call(name) {
        calls.push(name)
        return { content: [] }
      },
      async close() {
        calls.push('closed')
      },
    })
    await assert.rejects(first)
    if (second) {
      await second
    }
    assert.deepEqual(calls, sibling ? ['session_identify', 'ping'] : ['closed'])
    await sessions.close()
  }
})

test('a pending disable does not admit a new conversation into the same checkout', async () => {
  const arrived = Promise.withResolvers<void>()
  const release = Promise.withResolvers<void>()
  const { invoke, sessions } = fixture({
    connect: async () => ({
      async call(name) {
        if (name === 'enablement') {
          arrived.resolve()
          await release.promise
        }
        return { content: [] }
      },
      async close() {},
    }),
  })
  const disable = invoke('ses_A', 'enablement', { action: 'disable' })
  await arrived.promise
  try {
    await assert.rejects(invoke('ses_B'), /activation/)
  } finally {
    release.resolve()
    await disable
    await sessions.close()
  }
})

test('an approved disable blocks new calls during connect and releases on connection failure', async () => {
  const connecting = Promise.withResolvers<void>()
  const failed = Promise.withResolvers<Hub>()
  const { sessions, invoke } = fixture({
    connect: async (identity) => {
      if (!identity) {
        connecting.resolve()
        return failed.promise
      }
      return {
        async call() {
          return { content: [] }
        },
        async close() {},
      }
    },
  })
  const pending = invoke('ses_A', 'enablement', { action: 'disable' })
  await connecting.promise
  try {
    await assert.rejects(invoke('ses_B'), /activation/)
  } finally {
    failed.reject(Error('Hub unavailable'))
    await assert.rejects(pending, /Hub unavailable/)
  }
  await invoke('ses_B')
  await sessions.close()
})

test('a failed disable cannot evict an established owner at its final checkout check', async () => {
  const validating = Promise.withResolvers<void>()
  const resume = Promise.withResolvers<void>()
  const connecting = Promise.withResolvers<void>()
  const failure = Promise.withResolvers<Hub>()
  let checks = 0
  let opened = 0
  let closed = 0
  const { invoke, sessions } = fixture({
    verify: async (_id, admin) => {
      if (!admin && ++checks === 6) {
        validating.resolve()
        await resume.promise
      }
      return '/repo'
    },
    connect: async (identity) => {
      if (!identity) {
        connecting.resolve()
        return failure.promise
      }
      opened++
      return {
        async call() {
          return { content: [] }
        },
        async close() {
          closed++
        },
      }
    },
  })
  await invoke('ses_B')
  const live = invoke('ses_B')
  await validating.promise
  const disable = invoke('ses_A', 'enablement', { action: 'disable' })
  await connecting.promise
  resume.resolve()
  await assert.rejects(live, /activation/)
  failure.reject(Error('Hub unavailable'))
  await assert.rejects(disable, /Hub unavailable/)
  assert.equal(closed, 0)
  await invoke('ses_B')
  assert.equal(opened, 1)
  await sessions.close()
})

test('a lost connection fails the pending form, without replaying a write on recovery', async () => {
  let attempts = 0
  let closed = 0
  const { sessions, invoke } = fixture({
    connect: async () => ({
      async call(name) {
        if (name === 'scene_show') {
          attempts++
          throw Error('Lost HTTP reply')
        }
        return { content: [] }
      },
      async close() {
        closed++
      },
    }),
  })
  await assert.rejects(invoke('ses_A', 'scene_show'), /Delivery is uncertain/)
  assert.equal(closed, 1)
  await invoke()
  await sessions.close()
  assert.equal(attempts, 1)
  assert.equal(closed, 2)
})
