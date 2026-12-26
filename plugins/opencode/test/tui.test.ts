/** Record commands and host subscriptions without loading a second native renderer. */
import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import test from 'node:test'
import type { Plugin } from '@opencode/plugin/tui'
import type { Action, Response, Selection } from '../src/rpc.ts'
import { terminalOrigin } from '../src/origin.ts'

const hooks = registerHooks({
  resolve(name, context, next) {
    if (name !== '@opentui/solid') {
      return next(name, context)
    }
    return {
      shortCircuit: true,
      url: 'data:text/javascript,export const createElement=()=>({}),insert=()=>{},setProp=()=>{}',
    }
  },
})
const { default: tui } = await import('../src/tui.ts')
hooks.deregister()

type Command = { id: string; bind?: string; run: (input?: string) => unknown }
type Request = { sessionID: string; action: Action }
type Notice = (event: { data: { sessionID: string } }) => void
const pong: Response = { text: 'pong', summary: 'pong', error: false, history: 'pong' }

async function terminal(location: { directory: string } | null = { directory: '/test' }) {
  const commands = new Map<string, Command>()
  const messages: string[] = []
  const calls: unknown[] = []
  const state: { sessionID?: string; fail: boolean; status: string } = {
    sessionID: 'ses_owner',
    fail: false,
    status: 'connected',
  }
  let releases = 0
  let enabled: (() => boolean) | undefined
  const notices = new Map<string, Notice>()
  const reads: string[] = []
  const dataEvents = new Map<string, (event?: { data: { server: string } }) => void>()
  const prompts: string[] = []
  const selections: (string | number | undefined)[] = []
  const dispatched: string[] = []
  const prefs: Record<string, { compact: boolean; seconds: number }> = {}
  const subscribe = () => () => {
    releases++
  }
  const rpc = {
    events: {
      on: (name: string, handler: Notice) => {
        notices.set(name, handler)
        return () => {
          notices.delete(name)
          releases++
        }
      },
    },
    sidebar: async ({ sessionID }: { sessionID: string }) => {
      reads.push(sessionID)
      return { wake: false, status: state.status, scenes: [] }
    },
    wake: async (request: unknown): Promise<{ enabled: boolean; error?: string }> => {
      if (state.fail) {
        throw Error('unavailable')
      }
      calls.push(request)
      return { enabled: true }
    },
    connect: async () => {
      if (state.fail) {
        throw Error('lost')
      }
      return { status: state.status }
    },
    disconnect: async () => {
      if (state.fail) {
        throw Error('offline')
      }
      state.status = 'disconnected'
    },
    snapshot: async () => {
      if (state.fail) {
        throw Error('lost')
      }
      return { display: 'ready', pending: 1 }
    },
    choices: async (_request: {
      sessionID: string
      kind: Selection
    }): Promise<{ names: string[]; error?: string }> => ({ names: ['report'] }),
    run: async (request: Request, _options: { signal: AbortSignal }): Promise<Response> => {
      if (state.fail) {
        throw Error('lost')
      }
      calls.push(request)
      return pong
    },
  }
  const dialog = {
    select: async () => selections.shift(),
    prompt: async ({ value }: { value: string }): Promise<string | undefined> => {
      prompts.push(value)
      return undefined
    },
  }
  const ctx = {
    location,
    client: { rpc: () => rpc },
    storage: {
      store: () => {
        const profile = {}
        return [profile, async (apply: (p: object) => void) => apply(profile)]
      },
      memory: () => [prefs, (update: (p: typeof prefs) => void) => update(prefs)],
    },
    data: {
      on: (name: string, handler: () => void) => {
        dataEvents.set(name, handler)
        return subscribe()
      },
      location: { default: () => ({ directory: '/default' }) },
    },
    renderer: { width: 90, height: 30 },
    ui: {
      router: {
        current: () =>
          state.sessionID ? { type: 'session', sessionID: state.sessionID } : { type: 'home' },
      },
      slot: subscribe,
      dialog,
      toast: { show: ({ message }: { message: string }) => messages.push(message) },
    },
    keymap: {
      dispatch: (id: string) => dispatched.push(id),
      layer: (register: () => { commands: Command[]; enabled?: () => boolean }) => {
        const layer = register()
        if (layer.enabled) {
          enabled = layer.enabled
        }
        for (const entry of layer.commands) {
          commands.set(entry.id, entry)
        }
      },
    },
  } as unknown as Plugin.Context
  const dispose = await tui.setup(ctx)
  const run = async (id: string, input?: string) => {
    const cmd = commands.get(id === 'lux' ? id : `lux.${id}`)
    assert.ok(cmd, `Missing ${id}`)
    return await cmd.run(input)
  }
  assert.ok(enabled)
  return {
    run,
    dispose,
    state,
    rpc,
    dialog,
    notices,
    dataEvents,
    reads,
    prompts,
    commands,
    enabled,
    messages,
    calls,
    selections,
    dispatched,
    prefs,
    releases: () => releases,
  }
}

test('the terminal scopes commands to the visible conversation and unsubscribes on disposal', async () => {
  const { run, dispose, state, messages, calls, selections, dispatched, prefs, releases } =
    await terminal()
  try {
    await run('wake')
    assert.deepEqual(calls, [{ sessionID: 'ses_owner', enabled: 'toggle' }])
    assert.match(messages.at(-1) ?? '', /wake on/)
    await run('wake-on')
    await run('wake-off')
    assert.deepEqual(calls.splice(1), [
      { sessionID: 'ses_owner', enabled: true },
      { sessionID: 'ses_owner', enabled: false },
    ])
    await run('connect')
    await run('refresh')
    await run('ping')
    assert.deepEqual(messages.slice(-3), ['Lux connected', 'Display ready · 1 pending', 'pong'])
    await run('disconnect')
    assert.equal(messages.at(-1), 'Lux disconnected')
    await run('topic-recv', '9999')
    assert.match(messages.at(-1) ?? '', /Usage/)
    selections.push('layout', 'delivery', 10, 'refresh', undefined)
    for (let i = 0; i < 4; i++) {
      await run('controls')
    }
    assert.deepEqual(dispatched, ['lux.refresh'])
    assert.deepEqual(prefs.ses_owner, { compact: true, seconds: 10 })
    selections.push('"report"')
    await run('scene-inspect')
    assert.deepEqual(calls.at(-1), {
      sessionID: 'ses_owner',
      origin: terminalOrigin(),
      action: { verb: 'scene-inspect', input: '"report"' },
    })
    await run('scene-inspect')
    assert.equal(calls.length, 3)
    state.status = 'disabled'
    await run('connect')
    assert.match(messages.at(-1) ?? '', /enable/)
    state.status = 'offline'
    await run('connect')
    assert.match(messages.at(-1) ?? '', /ping/)
    state.fail = true
    for (const id of ['connect', 'refresh', 'wake']) {
      await run(id)
    }
    assert.match(messages.at(-1) ?? '', /did not answer/)
    state.sessionID = undefined
    for (const verb of ['wake', 'connect', 'refresh', 'ping', 'controls']) {
      await run(verb)
    }
    assert.equal(calls.length, 3)
    assert.equal(messages.filter((m) => m.includes('Open an OpenCode')).length, 5)
  } finally {
    await dispose?.()
  }
  assert.equal(releases(), 10)
})

test('server reconnection refreshes the visible session and disconnect failures are visible', async (t) => {
  const { run, state, dispose, messages, dataEvents, reads } = await terminal()
  t.after(async () => {
    await dispose?.()
  })
  await run('connect')
  state.status = 'disconnected'
  dataEvents.get('server.connected')!()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(reads.length >= 3)
  state.fail = true
  await run('disconnect')
  assert.match(messages.at(-1) ?? '', /could not confirm disconnect/)
  state.sessionID = undefined
  dataEvents.get('server.connected')!()
  await run('disconnect')
  assert.match(messages.at(-1) ?? '', /Open an OpenCode/)
})

test('a failed first read retries terminal selection before passive refreshes', async (t) => {
  const { dispose, rpc, dataEvents } = await terminal()
  t.after(async () => {
    await dispose?.()
  })
  const selected: boolean[] = []
  rpc.sidebar = async (input: { sessionID: string; selected?: boolean }) => {
    selected.push(!!input.selected)
    if (selected.length === 1) {
      throw Error('temporarily unavailable')
    }
    return { status: 'connected', wake: false, scenes: [] }
  }
  for (let n = 0; n < 3; n++) {
    dataEvents.get('server.connected')!()
    await new Promise((resolve) => setImmediate(resolve))
  }
  assert.deepEqual(selected, [true, true, false])
})

test('a failed sidebar read is retried on Lux transport changes but not unrelated traffic', async (t) => {
  const { dispose, rpc, run, dataEvents } = await terminal()
  t.after(async () => {
    await dispose?.()
  })
  let reads = 0
  let attempts = 0
  rpc.sidebar = async () => {
    reads++
    throw Error('offline')
  }
  dataEvents.get('mcp.status.changed')!({ data: { server: 'other' } })
  assert.equal(reads, 0)
  dataEvents.get('mcp.status.changed')!({ data: { server: 'lux' } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(reads, 1)
  rpc.connect = async () => {
    attempts++
    return { status: 'disconnected' }
  }
  await run('connect')
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(attempts, 2)
  dataEvents.get('location.shutdown')!()
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(attempts, 3)
})

test('switching conversations during an explicit connection still restores the new one', async (t) => {
  const { run, state, dispose, rpc, notices } = await terminal()
  t.after(async () => {
    await dispose?.()
  })
  const start = Promise.withResolvers<void>()
  const finish = Promise.withResolvers<void>()
  let calls = 0
  rpc.connect = async () => {
    if (++calls === 1) {
      start.resolve()
      await finish.promise
    }
    return { status: 'disconnected' }
  }
  const pending = run('connect')
  await start.promise
  state.status = 'disconnected'
  state.sessionID = 'ses_peer'
  notices.get('changed')!({ data: { sessionID: 'ses_peer' } })
  await new Promise((resolve) => setImmediate(resolve))
  finish.resolve()
  await pending
  assert.equal(calls, 2)
})

test('Escape cancels only the visible receive; unloading releases the other owner', async () => {
  const { run, dispose, state, commands, enabled, rpc, messages, selections } = await terminal()
  const pending = new Map<string, AbortSignal>()
  rpc.run = async ({ sessionID, action }, { signal }) => {
    assert.deepEqual(action, { verb: 'topic-recv', input: sessionID === 'ses_owner' ? '30' : '10' })
    pending.set(sessionID, signal)
    return new Promise<Response>((_, reject) =>
      signal.addEventListener('abort', () => reject(Error('cancelled')), { once: true }),
    )
  }
  assert.equal(commands.get('lux.cancel-receive')?.bind, 'escape')
  assert.equal(await run('cancel-receive'), false)
  selections.push('delivery', 30)
  await run('controls')
  const first = run('topic-recv')
  assert.equal(enabled(), true)
  const original = pending.get('ses_owner')
  assert.ok(original)
  await run('topic-recv', '1')
  assert.match(messages.at(-1) ?? '', /Already waiting/)
  assert.equal(pending.get('ses_owner'), original)
  state.sessionID = 'ses_peer'
  assert.equal(enabled(), false)
  assert.equal(await run('cancel-receive'), false)
  assert.equal(original.aborted, false)
  const second = run('topic-recv', '10')
  await run('cancel-receive')
  await second
  assert.equal(pending.get('ses_peer')?.aborted, true)
  assert.equal(enabled(), false)
  assert.equal(messages.at(-1), 'Lux event wait cancelled.')
  assert.equal(original.aborted, false)
  await dispose?.()
  await first
  assert.equal(original.aborted, true)
  assert.equal(messages.filter((m) => m.includes('cancelled')).length, 1)
  state.sessionID = 'ses_owner'
  assert.equal(enabled(), false)
  state.sessionID = undefined
  assert.equal(enabled(), false)
  assert.equal(await run('cancel-receive'), false)
})

test('choices seed editable arguments, respect denial and never dispatch a stale prompt', async (t) => {
  const { run, dispose, rpc, dialog, state, messages, selections, calls, prompts } =
    await terminal()
  t.after(async () => {
    await dispose?.()
  })
  const kinds: Selection[] = []
  rpc.choices = async ({ kind }) => {
    kinds.push(kind)
    return kind === 'frame' ? { names: [], error: 'Frame listing denied' } : { names: ['report'] }
  }
  await run('frame-end')
  assert.equal(messages.at(-1), 'Frame listing denied')
  assert.equal(prompts.length, 0)
  selections.push('"report"', '', '"report"')
  dialog.prompt = async ({ value }) => {
    prompts.push(value)
    return value ? value + '{"event":1}' : 'manual'
  }
  await run('topic-publish')
  await run('scene-inspect')
  assert.deepEqual(prompts, ['"report" ', ''])
  assert.deepEqual(kinds, ['frame', 'topic', 'scene'])
  assert.deepEqual(calls, [
    {
      sessionID: 'ses_owner',
      origin: terminalOrigin(),
      action: { verb: 'topic-publish', input: '"report" {"event":1}' },
    },
    {
      sessionID: 'ses_owner',
      origin: terminalOrigin(),
      action: { verb: 'scene-inspect', input: 'manual' },
    },
  ])
  dialog.prompt = async ({ value }) => {
    prompts.push(value)
    state.sessionID = 'ses_peer'
    return value + '[{"id":"note","set":{"content":"private"}}]'
  }
  await run('scene-update')
  assert.equal(prompts.at(-1), '"report" ')
  assert.equal(state.sessionID, 'ses_peer')
  rpc.choices = async () => {
    state.sessionID = 'ses_owner'
    return { names: [], error: 'private denial' }
  }
  await run('scene-clear')
  dialog.prompt = async () => {
    state.sessionID = 'ses_peer'
    throw Error('dialog closed')
  }
  await run('topic-subscribe')
  assert.equal(calls.length, 2)
  assert.deepEqual(messages, ['Frame listing denied', 'pong', 'pong'])
})

test('unavailable RPCs release the receive key and late replies stay with their owner', async (t) => {
  const { run, dispose, rpc, state, messages, enabled, reads, notices } = await terminal(null)
  t.after(async () => {
    await dispose?.()
  })
  const initialReads = reads.length
  for (const event of ['changed', 'inbox']) {
    const notify = notices.get(event)
    assert.ok(notify)
    notify({ data: { sessionID: 'ses_peer' } })
    notify({ data: { sessionID: 'ses_owner' } })
  }
  assert.deepEqual(reads.slice(initialReads), ['ses_owner', 'ses_owner'])
  await run('lux', 'unknown')
  assert.match(messages.at(-1) ?? '', /Usage: \/lux\/status/)
  state.fail = true
  await run('topic-recv', '10')
  assert.equal(enabled(), false)
  assert.match(messages.at(-1) ?? '', /did not answer.*status/)
  state.fail = false
  rpc.run = async () => ({ ...pong, unsaved: true })
  await run('topic-recv', '10')
  assert.equal(enabled(), false)
  assert.deepEqual(messages.slice(-2), [
    'Lux returned a result but could not save it to the conversation.',
    'pong',
  ])
  rpc.wake = async () => ({ enabled: false, error: 'Wake denied' })
  await run('wake')
  assert.equal(messages.at(-1), 'Wake denied')
  rpc.wake = async () => ({ enabled: false })
  await run('wake')
  assert.equal(messages.at(-1), 'Lux wake off')
  const before = messages.length
  for (const command of ['connect', 'wake', 'refresh', 'ping']) {
    state.sessionID = 'ses_owner'
    const reply = run(command)
    state.sessionID = 'ses_peer'
    await reply
  }
  assert.equal(messages.length, before)
})
