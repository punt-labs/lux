import { executable } from '../../scripts/executable.ts'
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdirSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { OpenCode } from '@opencode/client'
import { z } from 'zod'
import { providerURL, requestBody, toolOutput } from './provider.mjs'
import { installProduct } from './installer.mjs'
import { Lux } from '../../src/rpc.ts'
import { headers, origin } from './room.mjs'

/** @import { Args } from '../../src/hub.ts' */
/** @typedef {ReturnType<typeof OpenCode.make>} Client */

/**
 * An isolated conversation. Calls return the tool transcript unless the supplied
 * callback waits for an in-flight operation to interrupt. Removal ends ownership.
 * @typedef {object} ProbeSession
 * @property {string} id
 * @property {{
 *   (tool: string, args?: Args, interrupt?: undefined, skill?: string): Promise<string>
 *   (tool: string, args: Args, interrupt: () => Promise<void>, skill?: string): Promise<void>
 * }} call
 * @property {() => ReturnType<Client['session']['remove']>} remove
 */

/**
 * The private server runs for the duration of withHost's callback.
 * crash simulates abrupt server loss; expectWake arms one automatic
 * receive and exposes the results as the provider sees them.
 * @typedef {object} OpenCodeHost
 * @property {Client} client
 * @property {{directory: string}} location
 * @property {string} cwd
 * @property {string} markers
 * @property {string} version
 * @property {(title: string, effect?: 'allow'|'ask'|'deny') => Promise<ProbeSession>} session
 * @property {() => Promise<void>} crash
 * @property {(topic: string, scene_id: string) => WakeTurn} expectWake
 */

/**
 * @typedef {object} Turn
 * @property {string} name
 * @property {Args} args
 * @property {string} [skill]
 * @property {boolean} [attached]
 * @property {boolean} [sent]
 * @property {string[]} [names]
 * @property {unknown} [output] Validated as text after the session goes idle.
 * @property {number} [pictures] PNG pictures the model received with the result.
 */
/** @typedef {Turn & {topic: string, scene_id: string, results: string[]}} WakeTurn */
/** @typedef {Map<string, Turn | WakeTurn>} Turns */

const completion = z.object({
  model: z.string(),
  // Keep the entire message: the skill header can appear outside content.
  messages: z.array(z.looseObject({ role: z.string(), content: z.json().optional() })),
  tools: z.array(z.object({ function: z.object({ name: z.string() }) })).nullish(),
})

/**
 * Only the provider is scripted. A turn ends when OpenCode sends the tool
 * result back to the model. Ignore title generation and earlier turns.
 * @param {z.infer<typeof completion>} body
 * @param {import('node:http').ServerResponse} response
 * @param {Turns} turns
 */
function reply(body, response, turns) {
  // OpenCode sends a tool's picture in a user message after the tool result.
  // Find the prompt by its text, so that message does not look like a new turn.
  const i = body.messages.findLastIndex(
    (m) => m.role === 'user' && /lux-turn-\d+|Lux input is waiting/.test(JSON.stringify(m)),
  )
  const prompt = JSON.stringify(body.messages[i] ?? '')
  const wake = turns.get('wake')
  const auto =
    prompt.includes('Lux input is waiting') && wake && 'results' in wake ? wake : undefined
  const results = body.messages.slice(i + 1).filter((m) => m.role === 'tool')
  if (auto && body.tools?.length) {
    auto.results = results.map((m) => {
      assert.notEqual(m.content, undefined, 'Missing wake result')
      return JSON.stringify(m.content)
    })
    if (
      auto.scene_id &&
      results.length === 1 &&
      auto.results[0]?.includes(`event:${auto.topic}:`)
    ) {
      turns.set('inspect', { name: 'lux_scene_inspect', args: { scene_id: auto.scene_id } })
    }
  }
  const key = auto ? (results.length ? 'inspect' : 'wake') : prompt.match(/lux-turn-\d+/)?.[0]
  const turn = body.tools?.length && key ? turns.get(key) : undefined
  const result = results[auto ? 1 : 0]
  /** @type {{role:'assistant', content?:'complete', tool_calls?: {index:0, type:'function', id:string, function:{name:string, arguments:string}}[]}} */
  const delta = { role: 'assistant' }
  if (turn && body.tools && !result && !turn.sent) {
    if (turn.skill) {
      turn.attached = JSON.stringify(body.messages).includes(`# /${turn.skill} `)
    }
    turn.sent = true
    turn.names = body.tools.map((t) => t.function.name)
    delta.tool_calls = [
      {
        index: 0,
        type: 'function',
        id: `call_${key}`,
        function: { name: turn.name, arguments: JSON.stringify(turn.args) },
      },
    ]
  } else {
    if (turn && result) {
      turn.output = result.content
      turn.pictures =
        JSON.stringify(body.messages.slice(i + 1)).split('data:image/png;base64,').length - 1
    }
    delta.content = 'complete'
  }
  response.writeHead(200, { 'Content-Type': 'text/event-stream' })
  for (const choice of [
    { delta, finish_reason: null },
    { delta: {}, finish_reason: delta.tool_calls ? 'tool_calls' : 'stop' },
  ]) {
    const chunk = {
      id: `response_${key}`,
      object: 'chat.completion.chunk',
      created: 1,
      model: body.model,
      choices: [{ index: 0, ...choice }],
    }
    response.write(`data: ${JSON.stringify(chunk)}\n\n`)
  }
  response.end('data: [DONE]\n\n')
}

/**
 * Start a private checkout and loopback model, then wait for MCP discovery.
 * Omit plugin for the raw transport control. Direct mode bypasses Code Mode.
 * The caller owns root; this fixture stops the provider and server on return.
 * @param {{root: string, url: string, plugin?: string, direct: boolean}} options
 * @param {(host: OpenCodeHost) => Promise<void>} run
 */
export async function withHost({ root, url, plugin, direct }, run) {
  const cwd = join(root, 'checkout')
  const markers = join(cwd, '.punt-labs/local/lux')
  mkdirSync(markers, { recursive: true })
  writeFileSync(join(markers, 'enabled'), '')
  /** @type {NodeJS.ProcessEnv} */
  const env = {
    PATH: process.env.PATH,
    HOME: root,
    OPENCODE_DISABLE_MODELS_FETCH: '1',
    PROBE_API_KEY: 'fake',
    LUX_OPENCODE_URL: url,
  }
  if (direct) {
    env.LUX_OPENCODE_DIRECT = '1'
  }
  const options = { cwd, env }
  execFileSync(executable('git'), ['init', '-q'], options)
  execFileSync(
    executable('git'),
    [
      '-c',
      'user.name=Probe',
      '-c',
      'user.email=probe@example.invalid',
      'commit',
      '-qm',
      'Initial',
      '--allow-empty',
    ],
    options,
  )
  const version = execFileSync(executable('opencode'), ['--version'], options).toString().trim()
  assert.match(version, /^(?:opencode )?v?2\.6\.(?:4|6)$/)
  /** @type {Turns} */
  const turns = new Map()
  const provider = createServer((req, res) => {
    if (req.url !== '/v1/chat/completions') {
      return res.writeHead(404).end()
    }
    requestBody(req)
      .then((body) => reply(completion.parse(body), res, turns))
      .catch((/** @type {unknown} */ error) => {
        if (!res.headersSent) {
          res.writeHead(500)
        }
        res.end(String(error))
      })
  })
  provider.listen(0, '127.0.0.1')
  await once(provider, 'listening')
  /** @type {import('node:child_process').ChildProcess | undefined} */
  let child
  try {
    const baseURL = `${providerURL(provider)}/v1`
    const wheel = plugin && process.env.LUX_TEST_WHEELS
    if (wheel) {
      await installProduct(wheel, root, url)
    }
    const config = wheel
      ? {}
      : plugin
        ? { plugins: [plugin] }
        : {
            mcp: {
              servers: {
                lux: {
                  type: 'remote',
                  url,
                  headers,
                  oauth: false,
                  protocol: 'legacy',
                  codemode: !direct,
                },
              },
            },
          }
    writeFileSync(
      join(cwd, 'opencode.json'),
      JSON.stringify({
        ...config,
        model: 'probe/test',
        providers: {
          probe: {
            name: 'Probe',
            package: '@opencode/ai/providers/openai-compatible',
            env: ['PROBE_API_KEY'],
            settings: { baseURL },
            models: { test: { name: 'Test' } },
          },
        },
      }),
    )
    const server = spawn(
      executable('opencode'),
      ['serve', '--hostname', '127.0.0.1', '--port', '0'],
      options,
    )
    child = server
    let output = ''
    for (const stream of [server.stdout, server.stderr]) {
      stream.setEncoding('utf8').on('data', (/** @type {string} */ chunk) => {
        output += chunk
      })
    }
    const startup = AbortSignal.timeout(90000)
    async function waitForServer() {
      for (;;) {
        const password = output.match(/server password (\S+)/)?.[1]
        const baseUrl = output.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0]
        if (password && baseUrl) {
          return { password, baseUrl }
        }
        assert.equal(server.exitCode, null, 'private server exited during startup')
        await delay(50, undefined, { signal: startup })
      }
    }
    const { password, baseUrl } = await waitForServer()
    const client = OpenCode.make({
      baseUrl,
      headers: {
        Authorization: `Basic ${Buffer.from(`opencode:${password}`).toString('base64')}`,
      },
    })
    const location = { directory: cwd }
    for (;;) {
      const plugins = (await client.plugin.list({ location }, { signal: startup })).data
      const active = !plugin || plugins.some((p) => p.id === 'lux' && p.state.status === 'active')
      const lux = (await client.mcp.list({ location }, { signal: startup })).data.find(
        (s) => s.name === 'lux',
      )
      if (active && lux?.status.status === 'connected') {
        break
      }
      await delay(100, undefined, { signal: startup })
    }
    /** @type {OpenCodeHost['session']} */
    const session = async (title, effect = 'allow') => {
      const permissions = [{ action: plugin ? 'lux' : '*', resource: '*', effect }]
      const { id } = await client.session.create(
        { title, location, permissions },
        { signal: AbortSignal.timeout(90000) },
      )
      if (plugin) {
        await client.rpc(Lux).sidebar({ sessionID: id, origin, selected: true }, { location })
      }
      /**
       * @overload
       * @param {string} tool
       * @param {Args} [args]
       * @param {undefined} [interrupt]
       * @param {string} [skill]
       * @returns {Promise<string>}
       */
      /**
       * @overload
       * @param {string} tool
       * @param {Args} args
       * @param {() => Promise<void>} interrupt
       * @param {string} [skill]
       * @returns {Promise<void>}
       */
      /**
       * @param {string} tool
       * @param {Args} [args]
       * @param {() => Promise<void>} [interrupt]
       * @param {string} [skill]
       */
      async function call(tool, args = {}, interrupt, skill) {
        // The deliberate idle-lease wait and provider startup must not
        // consume the next turn's tool execution deadline.
        const signal = AbortSignal.timeout(90000)
        const text = `lux-turn-${turns.size}`
        /** @type {Turn} */
        const turn = direct
          ? { name: `lux_${tool}`, args }
          : {
              name: 'execute',
              args: { code: `return await tools.lux.${tool}(${JSON.stringify(args)})` },
            }
        turn.skill = skill
        turns.set(text, turn)
        if (skill) {
          await client.session.command({ sessionID: id, name: skill, text }, { signal })
        } else {
          await client.session.prompt({ sessionID: id, text }, { signal })
        }
        if (interrupt) {
          await interrupt()
          await client.session.interrupt({ sessionID: id }, { signal })
          await client.experimental.session.wait({ sessionID: id }, { signal })
          return
        }
        await client.experimental.session.wait({ sessionID: id }, { signal })
        assert.ok(turn.names?.includes(turn.name), `${turn.name} missing from ${turn.names}`)
        if (skill) {
          assert.ok(turn.attached, `Provider did not see /${skill}`)
        }
        assert.ok(typeof turn.output === 'string', `No ${tool} result in ${title}'s transcript`)
        const output = direct ? turn.output : toolOutput(turn.output)
        if (/^Lux, \d+ x \d+/.test(output)) {
          assert.equal(turn.pictures, 1, 'The model did not receive the picture')
        }
        return output
      }
      return {
        id,
        call,
        remove: () =>
          client.session.remove({ sessionID: id }, { signal: AbortSignal.timeout(90000) }),
      }
    }
    async function crash() {
      const exit = once(server, 'exit')
      server.kill('SIGKILL')
      await exit
    }
    /** @type {OpenCodeHost['expectWake']} */
    const expectWake = (topic, scene_id) => {
      /** @type {WakeTurn} */
      const turn = {
        topic,
        scene_id,
        name: 'lux_topic_recv',
        args: { timeout_seconds: 0 },
        results: [],
      }
      turns.delete('inspect')
      turns.set('wake', turn)
      return turn
    }
    await run({ session, cwd, markers, version, client, location, crash, expectWake })
  } finally {
    provider.close()
    provider.closeAllConnections()
    if (child?.pid && child.exitCode === null && !child.signalCode) {
      const exit = once(child, 'exit')
      child.kill()
      const terminate = setTimeout(() => child?.kill('SIGKILL'), 3000).unref()
      try {
        await exit
      } finally {
        clearTimeout(terminate)
      }
    }
  }
}
