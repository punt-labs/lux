import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile } from 'node:fs/promises'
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
import { Game, moveTopic, sceneId } from './board.ts'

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

/** Script the opponent locally: receive the move, patch the board and end the turn. */
function respond(res: ServerResponse, count: number, body: string, game: Game): void {
  if (count === 18) {
    const publish = {
      index: 0,
      id: 'self',
      type: 'function',
      function: {
        name: 'lux_topic_publish',
        arguments: JSON.stringify({ topic: moveTopic, payload: { marker: 'model-echo' } }),
      },
    }
    const reply = {
      choices: [
        { index: 0, delta: { role: 'assistant', tool_calls: [publish] }, finish_reason: 'tool_calls' },
      ],
    }
    res.writeHead(200, { 'content-type': 'text/event-stream' })
    res.end(`data: ${JSON.stringify(reply)}\n\ndata: [DONE]\n\n`)
    return
  }
  if (count > 15) {
    const reply = {
      choices: [
        {
          index: 0,
          delta: { role: 'assistant', content: 'Leaving the inbox unread.' },
          finish_reason: 'stop',
        },
      ],
    }
    res.writeHead(200, { 'content-type': 'text/event-stream' })
    res.end(`data: ${JSON.stringify(reply)}\n\ndata: [DONE]\n\n`)
    return
  }
  const imageTurn = count > 9
  const step = imageTurn ? (count % 2 === 0 ? 1 : 3) : ((count - 1) % 3) + 1
  let patch: object | undefined
  if (step === 2) {
    const request: unknown = JSON.parse(body)
    assert.ok(Value.Check(Type.Object({ messages: Type.Array(Type.Unknown()) }), request))
    const result = request.messages.at(-1)
    assert.ok(Value.Check(Type.Object({ role: Type.Literal('tool'), content: Type.String() }), result))
    patch = game.receive(result.content)
  }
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
    id: `call_${count}`,
    type: 'function',
    function: imageTurn
      ? { name: 'lux_display_screenshot', arguments: '{}' }
      : step === 1
        ? { name: 'lux_topic_recv', arguments: '{"timeout_seconds":0}' }
        : { name: 'lux_scene_update', arguments: JSON.stringify(patch) },
  }
  chunk(
    step < 3
      ? { role: 'assistant', tool_calls: [call] }
      : { role: 'assistant', content: game.outcome ?? 'Your turn' },
    null,
  )
  chunk({}, step < 3 ? 'tool_calls' : 'stop')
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
    const game = new Game()
    const calls: string[] = []
    const server = createServer((req: IncomingMessage, res: ServerResponse): void => {
      void text(req)
        .then((body: string): void => {
          calls.push(body)
          respond(res, calls.length, body, game)
        })
        .catch((error: unknown): void => {
          failure = String(error)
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
      models: [{ id: 'local', input: ['text', 'image'] }],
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
    // Install into the disposable Pi home and rely on normal package discovery.
    execFileSync(process.execPath, [cli, 'install', plugin], { cwd, env })
    const pi = spawn(
      process.execPath,
      [
        cli,
        '--mode',
        'rpc',
        '--no-session',
        '--no-mcp',
        '--no-skills',
        '--no-context-files',
        '--provider',
        'mock',
        '--model',
        'local',
        '--tools',
        'lux_topic_recv,lux_scene_update,lux_display_screenshot,lux_topic_publish',
        '-e',
        fileURLToPath(new URL('./capture-fixture.ts', import.meta.url)),
      ],
      {
        cwd,
        env: { ...env, LUX_PI_URL: `http://127.0.0.1:${port}/mcp` },
        stdio: ['pipe', 'pipe', 'inherit'],
      },
    )
    await once(pi, 'spawn')
    children.push(pi)
    const decisions: boolean[] = []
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
        if (msg.type === 'extension_ui_request' && msg.method === 'confirm') {
          const confirmed = decisions.shift()
          if (confirmed === undefined) failure = 'Unexpected confirmation request'
          pi.stdin.write(
            JSON.stringify({ type: 'extension_ui_response', id: msg.id, confirmed: confirmed === true }) +
              '\n',
          )
        }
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
    let last = ''
    const run = async (command: string, expected: RegExp): Promise<void> => {
      const id = String(++sequence)
      pi.stdin.write(JSON.stringify({ id, type: 'prompt', message: `/lux ${command}` }) + '\n')
      await wait(command, (): boolean => replies.has(id) && notices.length > 0)
      const result = notices.shift() ?? ''
      assert.match(result, expected)
      last = result
    }
    const quiet = async (turns: number): Promise<void> => {
      await delay(1000, undefined, { signal: t.signal })
      assert.equal(starts, turns)
      assert.equal(calls.length, turns * 3)
    }
    const publish = (marker: string, cell: number = 1, revision: number = 0): Promise<void> =>
      run(
        `topic-publish ${JSON.stringify({ topic: moveTopic, payload: { cell, revision, marker } })}`,
        /delivered:1/,
      )
    await run('connect', /Lux connected/)
    await run(`topic-subscribe ${JSON.stringify({ topic: moveTopic })}`, /subscribed:game.move/)
    await run(`scene-show ${JSON.stringify(game.board())}`, /shown:pi-crosses/)
    await publish('before-marker')
    await run('wake-on', /wake on/)
    await quiet(0)
    await run('topic-recv', /before-marker/)
    await publish('fresh-marker')
    await wait('wake turn', (): boolean => ends === 1)
    assert.equal(calls.length, 3)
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
    assert.match(prompt(calls[2]), /shown:pi-crosses/)
    assert.doesNotMatch(prompt(calls[1]), /before-marker|after-marker/)
    await run(`scene-inspect ${JSON.stringify({ scene_id: sceneId })}`, /cell-5/)
    const inspection: unknown = JSON.parse(last)
    const shape = Type.Object({
      elements: Type.Array(
        Type.Object({
          children: Type.Array(
            Type.Object({
              id: Type.String(),
              resolved_props: Type.Object({ label: Type.String(), disabled: Type.Boolean() }),
            }),
          ),
        }),
      ),
    })
    assert.ok(Value.Check(shape, inspection))
    const cells = inspection.elements.flatMap((row: (typeof inspection.elements)[number]) => row.children)
    assert.deepEqual(
      cells.map((cell: (typeof cells)[number]) => cell.resolved_props.label),
      ['X', '2', '3', '4', 'O', '6', '7', '8', '9'],
    )
    assert.deepEqual(
      cells
        .filter((cell: (typeof cells)[number]) => cell.resolved_props.disabled)
        .map((cell: (typeof cells)[number]) => cell.id),
      ['cell-1', 'cell-5'],
    )
    await publish('second', 2, 2)
    await wait('second turn', (): boolean => ends === 2)
    await publish('winning', 3, 4)
    await wait('third turn', (): boolean => ends === 3)
    await run(`scene-inspect ${JSON.stringify({ scene_id: sceneId })}`, /cell-9/)
    const final: unknown = JSON.parse(last)
    assert.ok(Value.Check(shape, final))
    const finished = final.elements.flatMap((row: (typeof final.elements)[number]) => row.children)
    assert.equal(
      finished.every((cell: (typeof finished)[number]) => cell.resolved_props.disabled),
      true,
    )
    assert.deepEqual(
      finished.map((cell: (typeof finished)[number]) => cell.resolved_props.label),
      ['X', 'X', 'X', '4', 'O', '6', '7', '8', 'O'],
    )
    assert.equal(game.outcome, 'X')
    await run(`scene-clear ${JSON.stringify({ scene_id: sceneId })}`, /cleared/)
    await run('wake-off', /wake off/)
    await publish('after-marker')
    await quiet(3)
    await run('topic-recv', /after-marker/)
    assert.equal(calls.length, 9)
    const attempt = async (answers: boolean[], files: number, shared: boolean): Promise<void> => {
      const expected = ends + 1
      decisions.push(...answers)
      pi.stdin.write(
        JSON.stringify({ type: 'prompt', id: String(++sequence), message: 'Test the synthetic capture.' }) +
          '\n',
      )
      await wait('capture turn', (): boolean => ends === expected)
      assert.equal(decisions.length, 0, `Unanswered confirmations: ${prompt(calls.at(-1)).slice(-450)}`)
      const captures = await readdir(join(home, 'screenshots')).catch((error: unknown): string[] => {
        if (error instanceof Error && 'code' in error && error.code === 'ENOENT') return []
        throw error
      })
      assert.equal(captures.length, files)
      assert.equal(prompt(calls.at(-1)).includes('data:image/png;base64,'), shared)
    }
    await attempt([false], 0, false)
    await attempt([true, false], 1, false)
    await attempt([true, true], 2, true)
    assert.equal(calls.length, 15)
    await run('wake-on', /wake on/)
    await publish('unread')
    await wait('unread turn', (): boolean => ends === 7)
    // Publish immediately: there is no grace period to rearm after settlement.
    assert.equal(starts, 7, 'do not replay the unread burst')
    await publish('new-input')
    await wait('fresh input behind unread burst', (): boolean => ends === 8)
    await run('wake-off', /wake off/)
    await run('topic-recv', /unread/)
    await run('topic-recv', /new-input/)
    assert.equal(calls.length, 17)
    await run('wake-on', /wake on/)
    pi.stdin.write(
      JSON.stringify({
        type: 'prompt',
        id: String(++sequence),
        message: 'Try to publish to your subscribed topic.',
      }) + '\n',
    )
    await wait('model publication', (): boolean => ends >= 9)
    await delay(1000, undefined, { signal: t.signal })
    assert.equal(starts, 9, 'a model publication must not start another billed turn')
    assert.match(prompt(calls[18]), /self-publication/)
    await run('topic-recv', /none/)
    // A checkout can be disabled externally while Pi is idle. Creating its
    // local settings tree and the marker in one burst must still retire Pi.
    const local = join(cwd, '.punt-labs/local/lux')
    await mkdir(local, { recursive: true })
    await writeFile(join(local, 'disabled'), '')
    await wait('checkout disabled while idle', (): boolean =>
      notices.some((message: string): boolean => message.includes('disabled')),
    )
    assert.match(notices.shift() ?? '', /connection lost/)
    assert.match(notices.shift() ?? '', /disabled/)
    await run('scene-ls', /No active Lux connection/)
    await run('disconnect', /disconnected/)
    assert.equal(calls.length, 19)
  },
)
