import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { chmod, mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { SceneIndex } from '../opencode/src/scene-index.ts'
import { Notices } from '../opencode/src/notices.ts'
import type { Hub } from '../opencode/src/hub.ts'
import lux from './index.ts'
import { session } from './session.ts'

type Host = Parameters<typeof lux>[0]
type EventHandler = Parameters<Host['on']>[1]
type Command = Parameters<Host['registerCommand']>[1]

await test('Pi commands reconnect only the consenting session and retire its owner on shutdown', async (t: TestContext): Promise<void> => {
  const cwd = await realpath(await mkdtemp(join(tmpdir(), 'pi-owner-')))
  t.after((): Promise<void> => rm(cwd, { recursive: true }))
  execFileSync('git', ['init', '-q'], { cwd })
  const markers = join(cwd, '.punt-labs/lux')
  await mkdir(markers, { recursive: true })
  const notices: string[] = []
  const resumed = Promise.withResolvers<void>()
  let restoring = false
  let closed = 0
  let refused = true
  let ready = false
  let name: string | undefined
  const identities: Record<string, unknown>[] = []
  const inbox = new Notices()
  const scenes = new SceneIndex()
  let runtime: ReturnType<typeof session> | undefined
  const footer: (string | undefined)[] = []
  const facts: unknown[] = []
  const listeners = new Map<string, (input: unknown) => void>()
  const sent = Promise.withResolvers<void>()
  let turns = 0
  const pixel =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg=='
  const dial = async (): Promise<Hub> => ({
    notices: inbox,
    scenes,
    checkpoint: async (): Promise<number> => inbox.revision,
    connectionID: ready ? '0123456789abcdef' : undefined,
    lost: new AbortController().signal,
    async call(name: string, args: Record<string, unknown>): ReturnType<Hub['call']> {
      if (name === 'display_screenshot')
        return {
          content: [
            { type: 'image', mimeType: 'image/png', data: pixel },
            { type: 'text', text: 'ignored' },
          ],
        }
      if (name === 'scene_ls') return { content: [], isError: false }
      if (name === 'topic_subscribe' || name === 'topic_unsubscribe') {
        assert.equal(args.topic, 'board.turn')
        return { content: [], isError: false }
      }
      assert.equal(name, 'session_identify')
      assert.equal(args.agent, 'pi')
      identities.push(args)
      return { content: [], isError: refused }
    },
    async close(): Promise<void> {
      closed++
    },
  })
  const probe = Promise.withResolvers<Awaited<ReturnType<Host['exec']>>>()
  let probes = 0
  const handlers = new Map<string, EventHandler>()
  const registered = new Map<string, Command>()
  const command = {
    handler(name: string, ctx: Parameters<Command['handler']>[1]): Promise<void> {
      const entry = registered.get(`lux:${name}`)
      assert.ok(entry, name)
      return entry.handler('', ctx)
    },
  }
  const ctx = {
    cwd,
    isIdle: (): boolean => true,
    hasPendingMessages: (): boolean => false,
    sessionManager: { getSessionId: (): string => 'one' },
    ui: {
      setStatus(key: string, value?: string): void {
        assert.equal(key, 'lux')
        footer.push(value)
      },
      notify: (message: string): void => {
        notices.push(message)
        if (restoring && message === 'Lux connected.') resumed.resolve()
      },
    },
  }
  lux(
    {
      events: {
        on(channel: string, listener: (input: unknown) => void): () => void {
          listeners.set(channel, listener)
          return (): void => {
            listeners.delete(channel)
          }
        },
        emit(channel: string, input: unknown): void {
          assert.equal(channel, 'punt-panel:lux')
          facts.push(input)
        },
      },
      getSessionName: (): string | undefined => name,
      sendMessage(
        message: Parameters<Host['sendMessage']>[0],
        options: Parameters<Host['sendMessage']>[1],
      ): void {
        assert.equal(options?.triggerTurn, true)
        assert.equal(message.customType, 'lux-input')
        turns++
        sent.resolve()
      },
      registerTool(tool: Parameters<Host['registerTool']>[0]): void {
        assert.match(tool.name, /^lux_(scene_|topic_|display_screenshot$)/)
      },
      on(event: string, handler: EventHandler): void {
        handlers.set(event, handler)
      },
      exec: (): ReturnType<Host['exec']> => {
        probes++
        return probe.promise
      },
      registerCommand(name: string, value: Command): void {
        registered.set(name, value)
      },
    },
    (...args: Parameters<typeof session>): ReturnType<typeof session> => {
      runtime = session(args[0], args[1], args[2], dial, join(cwd, 'prefs'), args[5], args[6])
      return runtime
    },
  )
  const start = handlers.get('session_start')
  const stop = handlers.get('session_shutdown')
  assert.ok(start && stop)
  t.after(async (): Promise<void> => stop({}, ctx))
  await command.handler('connect', ctx)
  assert.match(notices.join(' '), /unavailable/)
  await start({}, ctx)
  await handlers.get('session_info_changed')?.({ name }, ctx)
  await command.handler('connect', ctx)
  assert.equal(closed, 0)
  assert.match(notices.at(-1) ?? '', /disabled.*connect/)
  await writeFile(join(markers, 'enabled'), '')
  const noGrant = session(cwd, 'one', (): void => undefined, dial, join(cwd, 'prefs'))
  await noGrant.restore()
  await noGrant.stop()
  assert.equal(closed, 0, 'a refused connect must not leave a saved grant')
  await command.handler('connect', ctx)
  assert.equal(closed, 1)
  ready = true
  await command.handler('connect', ctx)
  assert.equal(closed, 2)
  refused = false
  await command.handler('connect', ctx)
  assert.equal(notices.at(-1), 'Lux connected.')
  await command.handler('display-screenshot', ctx)
  const path = notices.at(-1)
  assert.ok(path && path.startsWith(join(tmpdir(), 'lux-screenshot-')) && path.endsWith('.png'))
  t.after((): Promise<void> => rm(path))
  assert.equal((await stat(path)).mode & 0o777, 0o600)
  assert.equal(await readFile(path, 'base64'), pixel)
  assert.equal(turns, 0)
  const connected = { session: 'one', connected: true, titles: [], wake: 'off' }
  assert.deepEqual(facts, [{ session: 'one', connected: false, wake: 'off' }, connected])
  const replay = listeners.get('punt-panel:ready')
  assert.ok(replay)
  replay(null)
  replay({ session: 'two' })
  assert.equal(facts.length, 2)
  replay({ session: 'one' })
  assert.deepEqual(facts.slice(2), [connected])
  const shown = listeners.get('punt-panel:lux:shown')
  const hidden = listeners.get('punt-panel:lux:hidden')
  assert.ok(shown && hidden)
  shown(facts[1])
  assert.equal(footer.at(-1), 'Lux · connected · 0 scenes · wake off')
  shown(facts[2])
  assert.equal(footer.at(-1), undefined)
  hidden(facts[1])
  assert.equal(footer.at(-1), undefined)
  hidden(facts[2])
  assert.equal(footer.at(-1), 'Lux · connected · 0 scenes · wake off')
  const first = identities.at(-1)
  assert.equal(first?.friendly, 'Pi')
  name = '  Board\n  design  '
  await handlers.get('session_info_changed')?.({ name }, ctx)
  assert.deepEqual(identities.at(-1), { ...first, friendly: 'Pi · Board design' })
  name = undefined
  await handlers.get('session_info_changed')?.({ name }, ctx)
  assert.deepEqual(identities.at(-1), first)
  refused = true
  name = 'Private title'
  await handlers.get('session_info_changed')?.({ name }, ctx)
  assert.equal(notices.at(-1), 'Lux could not update the Projects menu title.')
  refused = false
  name = undefined
  assert.equal(closed, 2)
  assert.equal(footer.at(-1), 'Lux · connected · 0 scenes · wake off')
  scenes.accept({ kind: 'scene', scene_id: 'game', title: 'Private title' })
  assert.equal(footer.at(-1), 'Lux · connected · 1 scene · wake off')
  scenes.accept({ kind: 'scene', scene_id: 'game', title: 'Updated\ntitle' })
  scenes.accept({ kind: 'scene', scene_id: 'secret-id', title: '' })
  scenes.accept({ kind: 'scene_removed', scene_id: 'secret-id' })
  assert.deepEqual(facts.slice(3), [
    { ...connected, titles: ['Private title'] },
    { ...connected, titles: ['Updated title'] },
    { ...connected, titles: ['Updated title', 'Untitled'] },
    { ...connected, titles: ['Updated title'] },
  ])
  await command.handler('wake-on', ctx)
  assert.match(notices.at(-1) ?? '', /wake on/)
  assert.equal(footer.at(-1), 'Lux · connected · 1 scene · wake on')
  assert.deepEqual(facts.at(-1), { ...connected, titles: ['Updated title'], wake: 'on' })
  await handlers.get('ui_prompt_start')?.({}, ctx)
  inbox.accept({ kind: 'inbox', revision: 1, pending: true })
  await handlers.get('agent_settled')?.({ aborted: false }, ctx)
  assert.equal(turns, 0)
  await handlers.get('ui_prompt_end')?.({}, ctx)
  await sent.promise
  assert.equal(turns, 1)
  await handlers.get('ui_prompt_start')?.({}, ctx)
  await handlers.get('ui_prompt_end')?.({}, ctx)
  assert.equal(runtime?.wake?.status, 'on', 'closing a prompt inside a wake turn must not rearm unread input')
  for (const action of ['subscribe', 'unsubscribe']) {
    const topic = registered.get(`lux:topic-${action}`)
    assert.ok(topic)
    await topic.handler('{"topic":"board.turn"}', ctx)
    assert.equal(notices.at(-1), `${action}d:board.turn`)
  }
  await command.handler('scene-ls', ctx)
  assert.match(notices.at(-1) ?? '', /Unexpected Lux response/)
  const ping = command.handler('ping', ctx)
  await stop({}, ctx)
  const previous = notices.length
  probe.resolve({
    stdout: 'Lux repo integration: enabled — old',
    stderr: '',
    code: 0,
    killed: false,
    truncated: false,
  })
  await ping
  assert.equal(probes, 1, 'do not ping a retired checkout')
  assert.equal(notices.length, previous)
  assert.equal(closed, 3)
  assert.equal(listeners.size, 0)
  const retired = facts.length
  replay({ session: 'one' })
  assert.equal(facts.length, retired)
  assert.equal(footer.at(-1), undefined)
  const offline = session(
    cwd,
    'one',
    (): void => undefined,
    async (): Promise<never> => {
      throw Error('offline')
    },
    join(cwd, 'prefs'),
    { idle: (): boolean => true, send: (): never => assert.fail('unexpected wake') },
  )
  await offline.restore()
  assert.equal(offline.wake?.status, 'on', 'saved wake survives an offline Hub')
  await offline.stop()
  restoring = true
  await start({}, ctx)
  assert.equal(notices.filter((value: string): boolean => value === 'Lux connected.').length, 1)
  await resumed.promise
  assert.equal(notices.filter((line: string): boolean => line.startsWith('Lux wake on. New input')).length, 2)
  await command.handler('wake-off', ctx)
  assert.match(notices.at(-1) ?? '', /wake off/)
  await command.handler('disconnect', ctx)
  assert.equal(notices.at(-1), 'Lux disconnected.')
  assert.equal(closed, 4)
  assert.equal(footer.at(-1), undefined)
  assert.deepEqual(
    [...registered.keys()].filter((name: string): boolean => name.startsWith('lux:wake')),
    ['lux:wake', 'lux:wake-on', 'lux:wake-off'],
  )
  await command.handler('wake', ctx)
  assert.equal(footer.at(-1), 'Lux · disconnected · wake on')
  await command.handler('wake', ctx)
  assert.equal(footer.at(-1), undefined)
  await command.handler('wake-on', ctx)
  assert.equal(footer.at(-1), 'Lux · disconnected · wake on')
  await chmod(join(cwd, 'prefs'), 0o755)
  await command.handler('wake-off', ctx)
  assert.equal(footer.at(-1), 'Lux · disconnected · wake off · not saved')
  assert.deepEqual(facts.at(-1), { session: 'one', connected: false, wake: 'off' })
  const revoking = command.handler('wake-off', ctx)
  const disconnecting = command.handler('disconnect', ctx)
  await Promise.all([revoking, disconnecting, stop({}, ctx)])
  assert.equal(footer.at(-1), undefined)
  assert.match(notices.join('\n'), /wake setting was not saved.*restart/)
  assert.match(notices.join('\n'), /connection setting was not saved.*restart/)
  await chmod(join(cwd, 'prefs'), 0o700)
  const paused: string[] = []
  const resumedOff = session(
    cwd,
    'one',
    (message: string): void => {
      paused.push(message)
    },
    dial,
    join(cwd, 'prefs'),
    {
      idle: (): boolean => true,
      send: (): never => {
        throw Error('unexpected turn')
      },
    },
  )
  await resumedOff.restore()
  assert.equal(resumedOff.current, undefined)
  assert.equal(resumedOff.wake?.status, 'on')
  assert.match(paused.join(' '), /disconnected/)
  await resumedOff.stop()
  const nested = join(cwd, 'nested')
  await mkdir(nested)
  const other = session(
    nested,
    'two',
    (message: string): void => {
      notices.push(message)
    },
    dial,
    join(cwd, 'prefs'),
  )
  t.after((): Promise<void> => other.stop())
  await other.choose(true)
  const owner = other.current
  assert.ok(owner)
  execFileSync('git', ['init', '-q'], { cwd: nested })
  await assert.rejects(owner.authorize(), /checkout changed/)
  assert.equal(other.current, undefined)
})

await test('a nested checkout cannot inherit a parent connection', async (t: TestContext): Promise<void> => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'pi-root-')))
  t.after((): Promise<void> => rm(root, { recursive: true }))
  const cwd = join(root, 'nested')
  await mkdir(cwd)
  const notices: string[] = []
  let attempts = 0
  const create = (): ReturnType<typeof session> =>
    session(
      cwd,
      'id',
      (message: string): void => {
        notices.push(message)
      },
      async (): Promise<never> => {
        attempts++
        throw Error('unexpected dial')
      },
      join(root, 'prefs'),
    )
  const outside = create()
  await outside.restore()
  assert.equal(notices.length, 0)
  await outside.choose(true)
  await outside.stop()
  assert.match(notices.join(' '), /Git checkout/)
  execFileSync('git', ['init', '-q'], { cwd: root })
  const owner = create()
  await owner.restore()
  execFileSync('git', ['init', '-q'], { cwd })
  await mkdir(join(cwd, '.punt-labs/lux'), { recursive: true })
  await writeFile(join(cwd, '.punt-labs/lux/enabled'), '')
  await owner.choose(true)
  await owner.stop()
  assert.equal(attempts, 0)
  assert.match(notices.at(-1) ?? '', /checkout changed/)
  const original = session(
    root,
    'id',
    (message: string): void => {
      notices.push(message)
    },
    async (): Promise<never> => {
      throw Error('unexpected')
    },
    join(root, 'prefs'),
  )
  notices.length = 0
  await original.restore()
  await original.stop()
  assert.deepEqual(notices, [])
})
