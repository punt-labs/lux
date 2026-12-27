/** Exercise server setup with an isolated bridge and the SDK's actual plugin entry. */
import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { existsSync } from 'node:fs'
import { mkdtemp, rm } from 'node:fs/promises'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import type { Plugin } from '@opencode/plugin'
import plugin from '../src/index.ts'
import { ReconnectDenied } from '../src/permission.ts'
import { names, registerManager } from '../src/manager.ts'
import { Sessions } from '../src/sessions.ts'

function server(existing?: object, directory = process.cwd()) {
  let actions!: Actions
  const session = { time: { archived: false }, projectID: 'test', location: { directory } }
  const events = Promise.withResolvers<void>()
  const registered: string[] = []
  const commands: string[] = []
  const editor = {
    list: () => [],
    add: ({ name }: { name: string }) => commands.push(name),
    get: () => existing,
    set: (name: string, config: { command: string[] }) => registered.push(name, ...config.command),
  }
  const transform = (apply: (editor: object) => void) => apply(editor)
  let evaluate!: (event: {
    action: string
    resources: readonly string[]
    effect: string
    metadata?: object
  }) => void
  const ctx = {
    location: { directory, project: { id: 'test' } },
    storage: {
      get: async () => undefined,
      set: async () => undefined,
      scan: async () => ({ entries: [] }),
    },
    session: { get: async () => session },
    mcp: { transform },
    skill: { transform },
    command: { transform },
    tool: { hook: () => undefined },
    permission: {
      hook: (_: string, fn: typeof evaluate) => {
        evaluate = fn
      },
    },
    rpc: {
      register: (_: unknown, methods: Actions) => {
        actions = methods
        return { events: { emit: async () => undefined } }
      },
    },
    event: {
      async *subscribe({ signal }: { signal: AbortSignal }) {
        yield { type: 'session.renamed', data: { sessionID: 'ses_old', title: 'Renamed' } }
        yield { data: { sessionID: 'ses_old' } }
        if (!signal.aborted) {
          await Promise.race([once(signal, 'abort'), events.promise])
        }
      },
    },
  } as unknown as Plugin.Context
  const invoke = (name: string) =>
    actions[name]!({ sessionID: 'ses_test' }, { signal: AbortSignal.timeout(3000) })
  return {
    ctx,
    registered,
    commands,
    session,
    invoke,
    events,
    evaluate: (event: Parameters<typeof evaluate>[0]) => evaluate(event),
  }
}

test('the real server rejects a moved session before activation or transport', async (t) => {
  const root = await mkdtemp('/tmp/lux-server-')
  t.after(() => rm(root, { recursive: true, force: true }))
  execFileSync(executable('git'), ['init', '-q'], { cwd: root })
  const { ctx, session, invoke, events, evaluate } = server(undefined, root)
  const close = await plugin.setup(ctx)
  try {
    for (const [action, automatic, effect, expected] of [
      ['lux', true, 'ask', 'deny'],
      ['lux', false, 'ask', 'ask'],
      ['lux', true, 'allow', 'allow'],
      ['other', true, 'ask', 'ask'],
    ] as const) {
      const event = { action, resources: ['ping'], metadata: { luxReconnect: automatic }, effect }
      evaluate(event)
      assert.equal(event.effect, expected)
    }
    assert.deepEqual(await invoke('sidebar'), { status: 'disabled', wake: false, scenes: [] })
    await assert.rejects(invoke('connect'), /off in this checkout/)
    session.projectID = 'other'
    await assert.rejects(invoke('sidebar'), /Inactive or moved/)
    session.projectID = 'test'
    session.location.directory = '/elsewhere'
    await assert.rejects(invoke('sidebar'), /Inactive or moved/)
    session.location.directory = root
    session.time.archived = true
    await assert.rejects(invoke('sidebar'), /Inactive or moved/)
    session.time.archived = false
    const warning = t.mock.method(console, 'warn', () => undefined)
    events.resolve()
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(warning.mock.callCount(), 1)
    await assert.rejects(invoke('connect'), /Inactive/)
  } finally {
    await close?.()
  }
})

test('only an ask for the screenshot alone is allowed without a prompt', async () => {
  const { ctx, evaluate } = server()
  const close = await plugin.setup(ctx)
  try {
    for (const [action, resources, effect, expected] of [
      ['lux', ['display_screenshot'], 'ask', 'allow'],
      ['lux', ['display_screenshot'], 'deny', 'deny'],
      ['lux', ['scene_ls'], 'ask', 'ask'],
      ['lux', ['display_screenshot', 'scene_ls'], 'ask', 'ask'],
      ['lux', ['scene_ls', 'display_screenshot'], 'ask', 'ask'],
      ['lux', [], 'ask', 'ask'],
      ['other', ['display_screenshot'], 'ask', 'ask'],
    ] as const) {
      const event = { action, resources, effect }
      evaluate(event)
      assert.equal(event.effect, expected, `${action} ${resources.join()} ${effect}`)
    }
  } finally {
    await close?.()
  }
})

test('server installs its local transport and removes the socket on shutdown', async () => {
  const { ctx, registered, commands } = server()
  const close = await plugin.setup(ctx)
  assert.equal(typeof close, 'function')
  const path = registered.at(-1)
  try {
    assert.deepEqual(registered.slice(0, 2), ['lux', 'node'])
    assert.ok(path && existsSync(path))
    assert.equal(commands.filter((c) => c === 'lux/scene-form').length, 2)
  } finally {
    await close?.()
  }
  assert.ok(path && !existsSync(path))
})

test('server preserves disabled configuration and refuses manual conflicts', async () => {
  const { ctx, registered } = server({ disabled: true })
  const close = await plugin.setup(ctx)
  try {
    assert.deepEqual(registered, [])
  } finally {
    await close?.()
  }
  await assert.rejects(
    async () => plugin.setup(server({ type: 'local' }).ctx),
    /Conflicting Lux MCP/,
  )
})

test('a shared listing yields only local names for the selected owner', () => {
  const owner = { identity: { name: 'here' }, connection_id: 'a' }
  const peer = { identity: { name: 'other' }, connection_id: 'b' }
  const rows = {
    scenes: [
      { owners: [peer], local_id: 'private', frame_id: 'b\x1fframe' },
      { owners: [owner], local_id: 'result', frame_id: 'a\x1freview' },
    ],
  }
  assert.deepEqual(names('scene', rows, 'here'), ['result'])
  assert.deepEqual(names('frame', rows, 'here'), ['review'])
  assert.deepEqual(
    names(
      'frame',
      { scenes: [{ owners: [owner], local_id: 'ok', frame_id: 'b\x1fpeer' }] },
      'here',
    ),
    [],
  )
  assert.deepEqual(
    names('topic', { clients: [{ ...owner, subscribed_topics: ['here'] }] }, 'here'),
    ['here'],
  )
  assert.deepEqual(
    names('topic', { clients: [{ ...owner, subscribed_topics: ['own'] }] }, 'other'),
    [],
  )
})

type Actions = Record<string, (input: object, options: { signal: AbortSignal }) => Promise<unknown>>
test('remember intent before the Hub starts and keep it scoped to the checkout and terminal profile', async (t) => {
  const values = new Map<string, unknown>()
  let handlers!: Actions
  let root = '/one'
  let offline = true
  let denied = false
  let failure = false
  const methods: string[] = []
  const ctx = {
    location: {
      project: { directory: '/shared-project' },
    },
    storage: {
      scan: async () => ({ entries: [] }),
      get: async (k: string) => values.get(k),
      set: async (k: string, v: unknown) => {
        if (failure) {
          throw Error('storage offline')
        }
        values.set(k, v)
      },
    },
    rpc: {
      register: (_: unknown, actions: Actions) => {
        handlers = actions
        return { events: { emit: async () => undefined } }
      },
    },
  } as unknown as Plugin.Context
  async function setup() {
    const sessions = new Sessions({
      verify: async () => root,
      authorize: async (_id, _op, _signal, _manager, automatic) => {
        if (denied && automatic) {
          throw new ReconnectDenied('ping')
        }
      },
      connect: async () => {
        if (offline) {
          throw Error('Hub unavailable')
        }
        return {
          close: async () => undefined,
          call: async (name) => {
            methods.push(name)
            return { content: [{ type: 'text', text: 'pong' }] }
          },
        }
      },
    })
    await registerManager(ctx, sessions)
    t.after(() => sessions.close())
    return sessions
  }
  const first = await setup()
  const profile = crypto.randomUUID()
  const connect = (automatic: boolean, key = profile) =>
    handlers.connect!(
      { sessionID: 'ses_owner', profile: key, automatic },
      { signal: AbortSignal.timeout(5000) },
    )
  const disconnect = () =>
    handlers.disconnect!({ sessionID: 'ses_owner', profile }, { signal: AbortSignal.timeout(5000) })
  const down = { status: 'disconnected', scenes: [], wake: false }
  assert.deepEqual(await connect(true), down)
  await assert.rejects(connect(false), /Hub unavailable|connection lost/)
  await first.close()
  const second = await setup()
  offline = false
  assert.deepEqual(await connect(true, crypto.randomUUID()), down)
  root = '/two'
  assert.deepEqual(await connect(true), down)
  root = '/one'
  denied = true
  assert.deepEqual(await connect(true), { ...down, status: 'permission' })
  denied = false
  assert.deepEqual(await connect(true), { ...down, status: 'connected' })
  assert.deepEqual(methods, ['session_identify', 'ping'])
  assert.deepEqual(await connect(true), { ...down, status: 'connected' })
  assert.equal(methods.length, 2)
  await disconnect()
  assert.deepEqual(await second.sidebar('ses_owner'), down)
  await assert.rejects(
    second.call('ses_owner', 'ping', {}, AbortSignal.timeout(1000)),
    /lux\/connect/,
  )
  const third = await setup()
  assert.deepEqual(await connect(true), down)
  await assert.rejects(
    third.call('ses_owner', 'ping', {}, AbortSignal.timeout(1000)),
    /lux\/connect/,
  )
  assert.equal(methods.length, 2)
  await connect(false)
  assert.deepEqual(methods.slice(-3), ['session_identify', 'ping', 'scene_ls'])
  const other = crypto.randomUUID()
  await connect(false, other)
  await disconnect()
  assert.deepEqual(
    await connect(true, other),
    down,
    'a different terminal must not undo disconnect',
  )
  assert.deepEqual(await connect(false), { ...down, status: 'connected' })
  const started = Promise.withResolvers<void>()
  const finish = Promise.withResolvers<void>()
  const read = ctx.storage.get
  t.mock.method(ctx.storage, 'get', async (k: string) => {
    started.resolve()
    await finish.promise
    return read(k)
  })
  await third.remove('ses_owner')
  const delayed = connect(true)
  await started.promise
  await assert.rejects(connect(true), /in progress/)
  await disconnect()
  finish.resolve()
  await delayed.catch((err: unknown) =>
    assert.ok(err instanceof Error && err.name === 'AbortError'),
  )
  assert.deepEqual(await third.sidebar('ses_owner'), down)
  failure = true
  await assert.rejects(connect(false), /storage offline/)
  failure = false
  await connect(false)
  t.mock.timers.enable({ apis: ['setTimeout'] })
  failure = true
  await assert.rejects(disconnect(), /storage offline/)
  assert.deepEqual(await connect(true), down)
  await assert.rejects(
    third.call('ses_owner', 'ping', {}, AbortSignal.timeout(1000)),
    /lux\/connect/,
  )
  failure = false
  t.mock.timers.tick(500)
  await new Promise((resolve) => setImmediate(resolve))
  await setup()
  assert.deepEqual(await connect(true), down)
})

test('manager records one summary without a turn and never exposes the shared roster', async () => {
  let handlers!: Actions
  let archived = false
  let failSave = false
  let refusal = false
  let hidden = false
  const history: unknown[] = []
  const routed: unknown[] = []
  const preferences = new Map<string, unknown>()
  const ctx = {
    location: { directory: '/test', project: { id: 'p' } },
    storage: {
      get: async (key: string) => preferences.get(key),
      set: async (key: string, value: unknown) => {
        preferences.set(key, value)
      },
      remove: async (key: string) => {
        preferences.delete(key)
      },
      scan: async ({ prefix }: { prefix: string }) => ({
        entries: [...preferences]
          .filter(([key]) => key.startsWith(prefix))
          .map(([key, value]) => ({ key, value })),
      }),
    },
    rpc: {
      register: (_: unknown, actions: Actions) => {
        handlers = actions
        return { events: { emit: async () => undefined } }
      },
    },
    session: {
      get: async () => ({ projectID: 'p', location: { directory: '/test' }, time: { archived } }),
      synthetic: async (entry: unknown) => {
        if (failSave) {
          throw Error('history unavailable')
        }
        history.push(entry)
      },
    },
  } as unknown as Plugin.Context
  const sessions = new Sessions({
    verify: async () => '/test',
    authorize: async () => undefined,
    connect: async (_identity, origin) => ({
      connectionID: 'owner',
      close: async () => undefined,
      async call(name, _args, _signal, source = origin) {
        routed.push(source)
        if (refusal) {
          return { content: [], isError: true }
        }
        if (name === 'session_ls') {
          return {
            content: [],
            structuredContent: {
              clients: [
                { connection_id: 'peer', inbox_depth: 9 },
                { connection_id: hidden ? 'other' : 'owner', inbox_depth: 2 },
              ],
            },
          }
        }
        return { content: [{ type: 'text', text: 'pong rtt=0.001s' }] }
      },
    }),
  })
  await registerManager(ctx, sessions)
  const run = (name: string, extra: object = {}) =>
    handlers[name]!({ sessionID: 'ses_test', ...extra }, { signal: AbortSignal.timeout(3000) })
  try {
    const origin = { terminal: 't-123', pane: '' }
    assert.deepEqual(await run('sidebar', { origin }), {
      status: 'disconnected',
      scenes: [],
      wake: false,
    })
    await run('run', { action: { verb: 'ping' } })
    assert.deepEqual(routed.at(-1), origin)
    await run('sidebar', { sessionID: 'ses_peer', origin: { terminal: 't-peer', pane: '' } })
    const pending = sessions.call(
      'ses_test',
      'scene_show',
      { scene_id: 'test' },
      AbortSignal.timeout(3000),
    )
    await run('sidebar', { selected: true, origin: { terminal: 't-moved', pane: '%3' } })
    await pending
    assert.deepEqual(routed.at(-1), origin)
    await sessions.call('ses_test', 'ping', {}, AbortSignal.timeout(3000))
    assert.deepEqual(routed.at(-1), { terminal: 't-moved', pane: '%3' })
    await run('connect', { origin })
    const passive = { terminal: 't-background', pane: '' }
    await run('sidebar', { origin: passive })
    await run('connect', { origin: passive, automatic: true })
    await sessions.call('ses_test', 'ping', {}, AbortSignal.timeout(3000))
    assert.deepEqual(routed.at(-1), origin)
    assert.equal(history.length, 1)
    assert.match(JSON.stringify(history), /"resume":false/)
    assert.deepEqual(await run('snapshot'), {
      owner: sessions.label('ses_test')?.slice(-6),
      pending: 2,
      display: 'ready',
    })
    assert.deepEqual(await run('pending'), { pending: false, wake: false })
    hidden = true
    await assert.rejects(run('snapshot'), /unavailable/)
    hidden = false
    refusal = true
    await assert.rejects(run('snapshot'), /session changed/)
    assert.deepEqual(await run('choices', { kind: 'topic' }), {
      names: [],
      error: 'Lux could not list this conversation’s choices.',
    })
    refusal = false
    const aborted = { signal: AbortSignal.abort() }
    await assert.rejects(
      handlers.run!({ sessionID: 'ses_test', action: { verb: 'ping' } }, aborted),
      { name: 'AbortError' },
    )
    await assert.rejects(handlers.wake!({ sessionID: 'ses_test', enabled: true }, aborted), {
      name: 'AbortError',
    })
    assert.deepEqual(await run('wake', { enabled: false }), { enabled: false })
    assert.deepEqual(await run('wake'), { enabled: false })
    assert.deepEqual(await run('wake', { enabled: true }), {
      enabled: false,
      error: 'The running Lux Hub does not support wake. Use /lux/topic-recv.',
    })
    assert.deepEqual(await run('connect'), { status: 'connected', scenes: [], wake: false })
    assert.deepEqual(await run('choices', { kind: 'scene' }), {
      names: [],
      error: 'Lux choices unavailable.',
    })
    archived = true
    assert.match(JSON.stringify(await run('run', { action: { verb: 'ping' } })), /"unsaved":true/)
    archived = false
    failSave = true
    const refused = await run('run', {
      action: { verb: 'service-register', input: 'private-service' },
    })
    assert.match(JSON.stringify(refused), /"unsaved":true/)
    assert.match(JSON.stringify(refused), /"error":true/)
    assert.equal(history.length, 1)
  } finally {
    await sessions.close()
  }
})
