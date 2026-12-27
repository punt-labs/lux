import assert from 'node:assert/strict'
import test from 'node:test'
import lux from './index.ts'

type Host = Parameters<typeof lux>[0]
type Result = Awaited<ReturnType<Host['exec']>>
type Command = Parameters<Host['registerCommand']>[1]
const online = 'Lux repo integration: enabled\nDisplay running (pid 42) at /tmp/display.sock'
const ok = { stdout: `${online}\n`, stderr: '', code: 0, truncated: false, killed: false }

async function invoke(input: string, result: Result | Error = ok, ping?: Result): Promise<string[]> {
  const notices: string[] = []
  const calls: string[][] = []
  let run: Command['handler'] | undefined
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
      assert.equal(name, 'lux')
      run = command.handler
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
  assert.ok(run)
  await run(input, {
    cwd: '/example',
    ui: {
      notify(message: string, level?: 'info' | 'warning' | 'error'): void {
        notices.push(`${level}: ${message}`)
      },
    },
  })
  const expected = ['', 'status', 'ping'].includes(input.trim()) ? [['lux', 'status']] : []
  if (ping) expected.push(['lux', 'ping'])
  assert.deepEqual(calls, expected)
  return notices
}

await test('bare /lux and explicit status report the current checkout', async (): Promise<void> => {
  for (const input of ['', ' status ']) {
    assert.deepEqual(await invoke(input), [`info: ${online}`])
  }
})

await test('a stopped Display still reports activation and the socket', async (): Promise<void> => {
  const stdout = 'Lux repo integration: off (no git checkout)\nDisplay not running at /tmp/display.sock'
  assert.deepEqual(await invoke('status', { ...ok, code: 1, stdout }), [`warning: ${stdout}`])
})

await test('Pi returns a failed spawn as a result', async (): Promise<void> => {
  const missing = { ...ok, stdout: '', stderr: 'spawn lux ENOENT', code: 1 }
  assert.match((await invoke('', missing)).join(''), /^error: .*PATH/)
})

await test('unknown commands never reach the CLI', async (): Promise<void> => {
  for (const input of ['other', 'ping --help', 'status; exit']) {
    assert.match((await invoke(input)).join(' '), /Usage: .*wake-on.*wake-off.*billed/)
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
