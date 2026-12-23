/** Record commands and host subscriptions without loading a second native renderer. */
import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import test from 'node:test'
import type { Plugin } from '@opencode/plugin/tui'

const hooks = registerHooks({
  resolve(name, context, next) {
    if (name !== '@opentui/solid') return next(name, context)
    return {
      shortCircuit: true,
      url: 'data:text/javascript,export const createElement=()=>({}),insert=()=>{},setProp=()=>{}',
    }
  },
})
const { default: tui } = await import('../src/tui.ts')
hooks.deregister()

type Command = { id: string; run: (input?: string) => unknown }

test('the terminal scopes commands to the visible conversation and unsubscribes on disposal', async () => {
  const commands = new Map<string, Command>()
  const messages: string[] = []
  const calls: unknown[] = []
  let sessionID: string | undefined = 'ses_owner'
  let releases = 0
  let fail = false
  let status = 'connected'
  const selections: (string | number | undefined)[] = []
  const dispatched: string[] = []
  const prefs: Record<string, { compact: boolean; seconds: number }> = {}
  const subscribe = () => () => {
    releases++
  }
  const rpc = {
    events: { on: subscribe },
    sidebar: async () => ({ wake: false, status: 'connected', scenes: [] }),
    wake: async (request: unknown) => {
      if (fail) throw Error('unavailable')
      calls.push(request)
      return { enabled: true }
    },
    connect: async () => {
      if (fail) throw Error('lost')
      return { status }
    },
    snapshot: async () => {
      if (fail) throw Error('lost')
      return { display: 'ready', pending: 1 }
    },
    choices: async () => ({ names: ['report'] }),
    run: async (request: unknown) => {
      calls.push(request)
      return { text: 'pong', summary: 'pong', error: false }
    },
  }
  const ctx = {
    location: { directory: '/test' },
    client: { rpc: () => rpc },
    storage: { memory: () => [prefs, (update: (p: typeof prefs) => void) => update(prefs)] },
    data: { on: subscribe },
    renderer: { width: 90, height: 30 },
    ui: {
      router: { current: () => ({ type: 'session', sessionID }) },
      slot: subscribe,
      dialog: { select: async () => selections.shift() },
      toast: { show: ({ message }: { message: string }) => messages.push(message) },
    },
    keymap: {
      dispatch: (id: string) => dispatched.push(id),
      layer: (register: () => { commands: Command[] }) => {
        for (const entry of register().commands) commands.set(entry.id, entry)
      },
    },
  } as unknown as Plugin.Context
  const dispose = await tui.setup(ctx)
  const run = async (id: string, input?: string) => {
    const cmd = commands.get(`lux.${id}`)
    assert.ok(cmd, `Missing ${id}`)
    await cmd.run(input)
  }
  try {
    await run('wake')
    assert.deepEqual(calls, [{ sessionID: 'ses_owner', enabled: 'toggle' }])
    assert.match(messages.at(-1) ?? '', /wake on/)
    await run('connect')
    await run('refresh')
    await run('ping')
    assert.deepEqual(messages.slice(-3), ['Lux connected', 'Display ready · 1 pending', 'pong'])
    await run('topic-recv', '9999')
    assert.match(messages.at(-1) ?? '', /Usage/)
    selections.push('layout', 'delivery', 10, 'refresh', undefined)
    for (let i = 0; i < 4; i++) await run('controls')
    assert.deepEqual(dispatched, ['lux.refresh'])
    assert.deepEqual(prefs.ses_owner, { compact: true, seconds: 10 })
    selections.push('"report"')
    await run('scene-inspect')
    assert.deepEqual(calls.at(-1), {
      sessionID: 'ses_owner',
      action: { verb: 'scene-inspect', input: '"report"' },
    })
    await run('scene-inspect')
    assert.equal(calls.length, 3)
    status = 'disabled'
    await run('connect')
    assert.match(messages.at(-1) ?? '', /enable/)
    status = 'offline'
    await run('connect')
    assert.match(messages.at(-1) ?? '', /ping/)
    fail = true
    for (const id of ['connect', 'refresh', 'wake']) await run(id)
    assert.match(messages.at(-1) ?? '', /did not answer/)
    sessionID = undefined
    for (const verb of ['wake', 'connect', 'refresh', 'ping', 'controls']) await run(verb)
    assert.equal(calls.length, 3)
    assert.equal(messages.filter((m) => m.includes('Open an OpenCode')).length, 5)
  } finally {
    await dispose?.()
  }
  assert.equal(releases, 7)
})
