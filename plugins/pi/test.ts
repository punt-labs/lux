import assert from 'node:assert/strict'
import { chmod, mkdir, mkdtemp, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { privateStack } from './acceptance/stack.ts'
import lux from './index.ts'

await test('the demo refuses a symlink before reading stack state', async (): Promise<void> => {
  const directory = await mkdtemp(join(tmpdir(), 'lux-probe-'))
  const stack = join(directory, 'lux-demo-real')
  const link = join(directory, 'lux-demo-redirect')
  try {
    await mkdir(stack, { mode: 0o700 })
    await symlink(stack, link)
    // The parent permits traversal but not directory listings.
    await chmod(directory, 0o300)
    // A premature stat or read through the link would fail with ENOENT instead.
    await assert.rejects(privateStack(directory, link), /Supply the private root/)
    const file = join(stack, 'state.json')
    await writeFile(file, 'not a stack')
    await assert.rejects(privateStack(directory, stack), SyntaxError)
    await writeFile(file, JSON.stringify({ root: stack }))
    assert.deepEqual(await privateStack(directory, stack), { root: stack, state: { root: stack } })
    await rm(file)
    await symlink(join(stack, 'missing'), file)
    await assert.rejects(privateStack(directory, stack), /regular demo state file/)
    await assert.rejects(privateStack(directory, `${directory}/./lux-demo-real`), /Supply the private root/)
    await assert.rejects(privateStack(directory, join(directory, 'other')), /Supply the private root/)
  } finally {
    await chmod(directory, 0o700)
    await rm(directory, { recursive: true })
  }
})

type Host = Parameters<typeof lux>[0]
type Result = Awaited<ReturnType<Host['exec']>>
type Command = Parameters<Host['registerCommand']>[1]
const online = 'Lux repo integration: enabled\nDisplay running (pid 42) at /tmp/display.sock'
const ok = { stdout: `${online}\n`, stderr: '', code: 0, truncated: false, killed: false }

async function invoke(input: string, result: Result | Error = ok, ping?: Result): Promise<string[]> {
  const notices: string[] = []
  const calls: string[][] = []
  const commands = new Map<string, Command>()
  lux({
    getSessionName: (): string | undefined => undefined,
    sendMessage(): never {
      throw Error('unexpected turn')
    },
    registerTool(tool: Parameters<Host['registerTool']>[0]): void {
      assert.match(tool.name, /^lux_(scene_|topic_|display_screenshot$)/)
    },
    on(name: string): void {
      assert.match(name, /^(session_(start|shutdown|info_changed)|agent_settled|ui_prompt_(start|end))$/)
    },
    registerCommand(name: string, command: Command): void {
      assert.match(name, /^lux:[a-z-]+$/)
      assert.ok(!commands.has(name))
      commands.set(name, command)
    },
    async exec(file: string, args: string[], options: Parameters<Host['exec']>[2]): Promise<Result> {
      calls.push([file, ...args])
      assert.equal(options?.cwd, '/example')
      assert.ok(options?.timeout && options.maxBuffer)
      if (args[0] === 'ping' && ping) return ping
      if (result instanceof Error) throw result
      return result
    },
  })
  const expectedNames = [
    'status',
    'ping',
    'help',
    'connect',
    'disconnect',
    'wake',
    'wake-on',
    'wake-off',
    'display-screenshot',
    'scene-ls',
    'scene-show',
    'scene-update',
    'scene-inspect',
    'scene-clear',
    'topic-subscribe',
    'topic-unsubscribe',
    'topic-publish',
    'topic-recv',
  ]
  assert.deepEqual(
    new Set(commands.keys()),
    new Set(expectedNames.map((name: string): string => `lux:${name}`)),
  )
  const [verb, ...rest] = input.trim().split(/\s+/)
  const run = commands.get(`lux:${verb}`)
  assert.ok(run)
  await run.handler(rest.join(' '), {
    cwd: '/example',
    ui: {
      notify(message: string, level?: 'info' | 'warning' | 'error'): void {
        notices.push(`${level}: ${message}`)
      },
    },
  })
  const expected = ['status', 'ping'].includes(input.trim()) ? [['lux', 'status']] : []
  if (ping) expected.push(['lux', 'ping'])
  assert.deepEqual(calls, expected)
  return notices
}

await test('only prefixed Lux commands are registered and status reports the checkout', async (): Promise<void> => {
  assert.deepEqual(await invoke('status'), [`info: ${online}`])
  const help = (await invoke('help')).join(' ')
  assert.match(help, /lux:scene-show/)
  assert.match(help, /lux:topic-recv/)
  assert.match((await invoke('display-screenshot')).join(' '), /lux:connect/)
  assert.match((await invoke('scene-show not-json')).join(' '), /JSON/)
})

await test('a stopped Display still reports activation and the socket', async (): Promise<void> => {
  const stdout = 'Lux repo integration: off (no git checkout)\nDisplay not running at /tmp/display.sock'
  assert.deepEqual(await invoke('status', { ...ok, code: 1, stdout }), [`warning: ${stdout}`])
})

await test('Pi returns a failed spawn as a result', async (): Promise<void> => {
  const missing = { ...ok, stdout: '', stderr: 'spawn lux ENOENT', code: 1 }
  assert.match((await invoke('status', missing)).join(''), /^error: .*PATH/)
})

await test('unexpected arguments never reach the CLI or change settings', async (): Promise<void> => {
  for (const input of [
    'connect other',
    'ping --help',
    'status ; exit',
    'wake off',
    'display-screenshot extra',
  ]) {
    assert.match((await invoke(input)).join(' '), /Usage: \/lux:/)
  }
})

await test('ping checks checkout activation first and reports latency', async (): Promise<void> => {
  const pong = { ...ok, stdout: 'pong rtt=0.016s\n' }
  assert.deepEqual(await invoke('ping', ok, pong), ['info: pong rtt=0.016s'])
  const enabled = online.replace('enabled', 'enabled — /example/.punt-labs/local/lux/enabled')
  assert.deepEqual(await invoke('ping', { ...ok, stdout: enabled }, pong), ['info: pong rtt=0.016s'])
  const failed = await invoke('ping', ok, { ...pong, code: 1, stderr: 'Hub unreachable' })
  assert.match(failed.join(''), /^error: Lux ping.*Hub/)
  for (const stdout of ['Lux repo integration: off (no git checkout)', 'unexpected']) {
    assert.match((await invoke('ping', { ...ok, stdout })).join(''), /^warning: Lux is not enabled/)
  }
})

await test('failures never display partial status as healthy', async (): Promise<void> => {
  for (const result of [
    new Error('spawn failure'),
    { ...ok, code: 1 },
    { ...ok, killed: true },
    { ...ok, truncated: true },
    { ...ok, stdout: ' ' },
  ]) {
    const notices = await invoke('status', result)
    assert.equal(notices.length, 1)
    assert.match(notices.join(''), /^error: /)
  }
})
