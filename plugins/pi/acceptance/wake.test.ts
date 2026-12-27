import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises'
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createInterface } from 'node:readline'
import { text } from 'node:stream/consumers'
import test, { type TestContext } from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { Type } from 'typebox'
import { Value } from 'typebox/value'

const project = fileURLToPath(new URL('../../../', import.meta.url))
const bin = join(project, '.venv/bin')
const rpc = Type.Object({
  type: Type.String(),
  method: Type.Optional(Type.String()),
  message: Type.Optional(Type.Unknown()),
  success: Type.Optional(Type.Boolean()),
  id: Type.Optional(Type.String()),
  error: Type.Optional(Type.String()),
})

/** Terminate only our own process and await exit before removing its private home. */
async function stop(child: ChildProcess): Promise<void> {
  if (child.exitCode !== null || child.signalCode !== null) return
  const exited = once(child, 'exit')
  const timer = setTimeout((): void => {
    child.kill('SIGKILL')
  }, 5000)
  try {
    child.kill()
    await exited
  } finally {
    clearTimeout(timer)
  }
}

/** Return one tool request, then stop. No prompt is ever sent to an external provider. */
function respond(res: ServerResponse, first: boolean): void {
  res.writeHead(200, { 'content-type': 'text/event-stream' })
  const chunk = (delta: object, finish: string | null): void => {
    const body = {
      id: 'test',
      object: 'chat.completion.chunk',
      created: 1,
      model: 'local',
      choices: [{ index: 0, delta, finish_reason: finish }],
    }
    res.write(`data: ${JSON.stringify(body)}\n\n`)
  }
  const call = {
    index: 0,
    id: 'call_one',
    type: 'function',
    function: { name: 'lux_topic_recv', arguments: '{"timeout_seconds":0}' },
  }
  chunk(first ? { role: 'assistant', tool_calls: [call] } : { role: 'assistant', content: 'Received' }, null)
  chunk({}, first ? 'tool_calls' : 'stop')
  res.end('data: [DONE]\n\n')
}

await test(
  'packaged Pi wakes for fresh input only; the model must explicitly receive the event',
  { timeout: 180000 },
  async (t: TestContext): Promise<void> => {
    const home = await realpath(await mkdtemp(join(tmpdir(), 'lux-pi-rpc-')))
    const cwd = join(home, 'checkout')
    const dir = join(home, '.pi/agent')
    const plugin = join(home, 'package')
    const env = {
      HOME: home,
      PATH: process.env.PATH,
      PI_CODING_AGENT_DIR: dir,
      XDG_RUNTIME_DIR: home,
      LUX_SOCKET: join(home, 'display.sock'),
    }
    const calls: string[] = []
    const server = createServer((req: IncomingMessage, res: ServerResponse): void => {
      void text(req)
        .then((body: string): void => {
          calls.push(body)
          respond(res, calls.length === 1)
        })
        .catch((): void => {
          res.destroy()
        })
    })
    const children: ChildProcess[] = []
    let hubLog = ''
    t.after(async (): Promise<void> => {
      server.closeAllConnections()
      server.close()
      for (const child of children.reverse()) await stop(child)
      await rm(home, { recursive: true, force: true })
      assert.doesNotMatch(hubLog, /\[ERROR\]|Traceback/)
    })
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const address = server.address()
    assert.ok(address && typeof address !== 'string')
    const model = {
      api: 'openai-completions',
      baseUrl: `http://127.0.0.1:${address.port}/v1`,
      apiKey: 'local-only',
      models: [{ id: 'local' }],
    }
    await mkdir(dir, { recursive: true })
    await writeFile(join(dir, 'models.json'), JSON.stringify({ providers: { mock: model } }))
    execFileSync('git', ['init', '-q', cwd], { env })
    await mkdir(join(cwd, '.punt-labs/lux'), { recursive: true })
    await writeFile(join(cwd, '.punt-labs/lux/enabled'), '')
    execFileSync(
      join(bin, 'python'),
      ['-m', 'zipfile', '-e', join(project, 'src/punt_lux/installation/pi.zip'), plugin],
      { cwd, env },
    )
    const hub = spawn(join(bin, 'luxd-hub'), ['--port', '0'], {
      cwd,
      env,
      stdio: ['ignore', 'ignore', 'pipe'],
    })
    hub.stderr.setEncoding('utf8').on('data', (chunk: string): void => {
      hubLog += chunk
    })
    await once(hub, 'spawn')
    children.push(hub)
    let port = 0
    while (!port) {
      assert.ok(hub.exitCode === null && hub.signalCode === null, `Hub exited during startup: ${hubLog}`)
      await delay(100, undefined, { signal: t.signal })
      port = Number(await readFile(join(home, '.punt-labs/lux/hub.port'), 'utf8').catch((): string => ''))
    }
    assert.ok(Number.isInteger(port) && port > 0 && port <= 65535 && port !== 8430)
    const cli = join(project, 'plugins/pi/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js')
    const pi = spawn(
      process.execPath,
      [
        cli,
        '--mode',
        'rpc',
        '--no-session',
        '--no-extensions',
        '--no-mcp',
        '--no-skills',
        '--no-context-files',
        '--provider',
        'mock',
        '--model',
        'local',
        '--tools',
        'lux_topic_recv',
        '-e',
        plugin,
      ],
      {
        cwd,
        env: { ...env, LUX_PI_URL: `http://127.0.0.1:${port}/mcp` },
        stdio: ['pipe', 'pipe', 'inherit'],
      },
    )
    await once(pi, 'spawn')
    children.push(pi)
    const replies = new Set<string>()
    const notices: string[] = []
    let failure = ''
    let starts = 0
    let ends = 0
    createInterface({ input: pi.stdout }).on('line', (line: string): void => {
      try {
        const msg: unknown = JSON.parse(line)
        if (!Value.Check(rpc, msg)) return
        if (msg.type === 'extension_error' || msg.success === false) failure = msg.error ?? line
        if (msg.type === 'response' && msg.id && msg.success) replies.add(msg.id)
        if (msg.type === 'extension_ui_request' && msg.method === 'notify' && typeof msg.message === 'string')
          notices.push(msg.message)
        if (msg.type === 'agent_start') starts++
        if (msg.type === 'agent_end') ends++
      } catch {
        failure = 'Invalid Pi RPC output'
      }
    })
    const wait = async (label: string, ready: () => boolean): Promise<void> => {
      const deadline = Date.now() + 45000
      while (!ready()) {
        assert.ok(!failure, failure)
        assert.ok(pi.exitCode === null && pi.signalCode === null, `Pi exited during ${label}`)
        assert.ok(Date.now() < deadline, `Timed out: ${label}`)
        await delay(20, undefined, { signal: t.signal })
      }
      assert.ok(!failure, failure)
    }
    let sequence = 0
    const run = async (command: string, expected: RegExp): Promise<void> => {
      const id = String(++sequence)
      pi.stdin.write(JSON.stringify({ id, type: 'prompt', message: `/lux ${command}` }) + '\n')
      await wait(command, (): boolean => replies.has(id) && notices.length > 0)
      assert.match(notices.shift() ?? '', expected)
    }
    const quiet = async (turns: number): Promise<void> => {
      await delay(1000, undefined, { signal: t.signal })
      assert.equal(starts, turns)
      assert.equal(calls.length, turns * 2)
    }
    const publish = (cell: string): Promise<void> =>
      run(`topic-publish ${JSON.stringify({ topic: 'game.move', payload: { cell } })}`, /delivered:1/)
    await run('connect', /Lux connected/)
    await run('topic-subscribe {"topic":"game.move"}', /subscribed:game.move/)
    await publish('before-marker')
    await run('wake-on', /wake on/)
    await quiet(0)
    await run('topic-recv', /before-marker/)
    await publish('fresh-marker')
    await wait('wake turn', (): boolean => ends === 1)
    assert.equal(calls.length, 2)
    const messages = Type.Object({ messages: Type.Array(Type.Unknown()) })
    const prompt = (body: string | undefined): string => {
      assert.ok(body)
      const data: unknown = JSON.parse(body)
      assert.ok(Value.Check(messages, data))
      return JSON.stringify(data.messages)
    }
    assert.match(prompt(calls[0]), /Lux input is waiting/)
    assert.doesNotMatch(prompt(calls[0]), /before-marker|fresh-marker|after-marker/)
    assert.match(prompt(calls[1]), /fresh-marker/)
    assert.doesNotMatch(prompt(calls[1]), /before-marker|after-marker/)
    await run('wake-off', /wake off/)
    await publish('after-marker')
    await quiet(1)
    await run('topic-recv', /after-marker/)
    await run('disconnect', /disconnected/)
    assert.equal(calls.length, 2)
  },
)
