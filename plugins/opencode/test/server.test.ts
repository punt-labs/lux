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
  const ctx = {
    location: { directory, project: { id: 'test' } },
    session: { get: async () => session },
    mcp: { transform },
    skill: { transform },
    command: { transform },
    tool: { hook: () => undefined },
    rpc: {
      register: (_: unknown, methods: Actions) => {
        actions = methods
        return { events: { emit: async () => undefined } }
      },
    },
    event: {
      async *subscribe({ signal }: { signal: AbortSignal }) {
        yield { data: { sessionID: 'ses_old' } }
        if (!signal.aborted) {
          await Promise.race([once(signal, 'abort'), events.promise])
        }
      },
    },
  } as unknown as Plugin.Context
  const invoke = (name: string) =>
    actions[name]!({ sessionID: 'ses_test' }, { signal: AbortSignal.timeout(3000) })
  return { ctx, registered, commands, session, invoke, events }
}

test('the real server rejects a moved session before activation or transport', async (t) => {
  const root = await mkdtemp('/tmp/lux-server-')
  t.after(() => rm(root, { recursive: true, force: true }))
  execFileSync(executable('git'), ['init', '-q'], { cwd: root })
  const { ctx, session, invoke, events } = server(undefined, root)
  const close = await plugin.setup(ctx)
  try {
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
test('manager records one summary without a turn and never exposes the shared roster', async () => {
  let handlers!: Actions
  let archived = false
  let failSave = false
  let refusal = false
  let hidden = false
  const history: unknown[] = []
  const ctx = {
    location: { directory: '/test', project: { id: 'p' } },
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
    connect: async () => ({
      connectionID: 'owner',
      close: async () => undefined,
      async call(name) {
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
    assert.deepEqual(await run('sidebar'), { status: 'disconnected', scenes: [], wake: false })
    await run('run', { action: { verb: 'ping' } })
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
