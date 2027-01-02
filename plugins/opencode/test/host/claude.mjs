// Optional cross-host proof. A loopback provider scripts Claude Code's tool
// calls. The CLI owns the real MCP handshake, tool requests and results.
import { executable } from '../../scripts/executable.ts'
import { headers } from './room.mjs'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { join } from 'node:path'
import { z } from 'zod'
import { providerURL, requestBody, toolOutput } from './provider.mjs'

/** @import { Control } from './control.mjs' */
/** @import { Args } from '../../src/hub.ts' */

/**
 * One tool request is outstanding until Claude echoes its ID in the next POST.
 * @typedef {{name: string, input: Args, id: string, resolve: (text: string) => void}} Task
 */

const request = z.object({
  model: z.string(),
  tools: z.array(z.object({ name: z.string() })).optional(),
  messages: z.array(z.object({ content: z.unknown() })),
})
// Text and other sibling blocks need not contain a tool result.
const parts = z.array(
  z.object({
    tool_use_id: z.string().optional(),
    is_error: z.boolean().optional(),
    content: z.unknown().optional(),
  }),
)
const output = z.union([z.string(), z.array(z.object({ text: z.string().optional() }))])

const tools = [
  'session_identify',
  'session_ls',
  'scene_show',
  'scene_update',
  'scene_inspect',
  'scene_ls',
  'menu_set',
  'menu_ls',
  'topic_subscribe',
  'topic_recv',
].map((name) => `mcp__lux__${name}`)

/**
 * Stream a single tool-use block, including its input as a JSON delta.
 * @param {import('node:http').ServerResponse} res
 * @param {string} model
 * @param {number} index
 * @param {Task} task
 */
function complete(res, model, index, task) {
  const block = { type: 'tool_use', id: task.id, name: task.name }
  res.writeHead(200, { 'Content-Type': 'text/event-stream' })
  /**
   * @param {'message_start'|'content_block_start'|'content_block_delta'|'content_block_stop'|'message_delta'|'message_stop'} type
   * @param {Record<string, z.infer<ReturnType<typeof z.json>>>} data
   */
  function send(type, data) {
    res.write(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`)
  }
  send('message_start', {
    message: {
      id: `msg_${index}`,
      type: 'message',
      role: 'assistant',
      content: [],
      model,
      stop_reason: null,
      stop_sequence: null,
      usage: { input_tokens: 1, output_tokens: 1 },
    },
  })
  send('content_block_start', { index: 0, content_block: { ...block, input: {} } })
  send('content_block_delta', {
    index: 0,
    delta: { type: 'input_json_delta', partial_json: JSON.stringify(task.input) },
  })
  send('content_block_stop', { index: 0 })
  send('message_delta', {
    delta: { stop_reason: 'tool_use', stop_sequence: null },
    usage: { output_tokens: 10 },
  })
  send('message_stop', {})
  res.end()
}

/**
 * Run the control through Claude Code's HTTP MCP client. The loopback provider
 * holds each response until the probe schedules a call or teardown releases it.
 * @param {string} url Private Hub MCP endpoint.
 * @param {string} cwd Checkout inside the temporary Claude home.
 * @param {(control: Control) => Promise<void>} run
 */
export async function withClaude(url, cwd, run) {
  const home = join(cwd, '..')
  /** @type {PromiseWithResolvers<Error>} */
  const stopped = Promise.withResolvers()
  let index = 0
  /** @type {PromiseWithResolvers<Task | null>} */
  let next = Promise.withResolvers()
  /** @type {Task | undefined} */
  let pending
  /**
   * @param {import('node:http').IncomingMessage} req
   * @param {import('node:http').ServerResponse} res
   */
  async function respond(req, res) {
    const { messages, tools: catalog, model } = request.parse(await requestBody(req))
    const names = catalog?.map((t) => t.name) ?? []
    if (!names.includes('mcp__lux__scene_show')) {
      throw Error('Claude Code did not discover the private Lux tools')
    }
    if (pending) {
      const prior = pending
      const result = parts
        .parse(messages.at(-1)?.content)
        .find((part) => part.tool_use_id === prior.id)
      assert.ok(result && !result.is_error, `Claude Code failed to execute ${prior.name}`)
      const content = output.parse(result.content)
      const text = typeof content === 'string' ? content : content.map((p) => p.text).join('')
      pending = undefined
      next = Promise.withResolvers()
      prior.resolve(toolOutput(text))
    }
    const task = await next.promise
    if (!task) {
      return res.end()
    }
    pending = task
    assert.ok(names.includes(task.name), `Tool missing: ${task.name}`)
    complete(res, model, ++index, task)
  }
  const server = createServer((req, res) => {
    if (req.method !== 'POST' || req.url?.split('?')[0] !== '/v1/messages') {
      return res.writeHead(404).end()
    }
    respond(req, res).catch((/** @type {unknown} */ error) => {
      stopped.resolve(error instanceof Error ? error : Error(String(error)))
      if (!res.headersSent) {
        res.writeHead(500)
      }
      res.end()
    })
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const child = spawn(
    executable('claude'),
    [
      '--bare',
      '--print',
      '--strict-mcp-config',
      '--no-session-persistence',
      '--model',
      'claude-sonnet-4-6',
      '--mcp-config',
      JSON.stringify({ mcpServers: { lux: { type: 'http', url, headers } } }),
      '--allowedTools',
      tools.join(','),
      '--',
      'Exercise the local Lux fixture.',
    ],
    {
      cwd,
      env: {
        PATH: process.env.PATH,
        HOME: home,
        CLAUDE_CONFIG_DIR: join(home, '.claude'),
        ANTHROPIC_BASE_URL: providerURL(server),
        ANTHROPIC_API_KEY: 'fixture',
        ENABLE_TOOL_SEARCH: 'false',
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1',
      },
      stdio: ['ignore', 'ignore', 'pipe'],
    },
  )
  child.stderr.resume()
  const exit = once(child, 'exit').then(
    () => stopped.resolve(Error(`Claude Code exited: ${child.exitCode}`)),
    (/** @type {unknown} */ error) =>
      stopped.resolve(error instanceof Error ? error : Error(String(error))),
  )
  const deadline = setTimeout(() => stopped.resolve(Error('Claude Code fixture timeout')), 90000)
  /** @type {Control['call']} */
  const call = async (op, input = {}) => {
    deadline.refresh()
    const name = `mcp__lux__${op}`
    assert.ok(tools.includes(name), `Fixture has no permission for ${name}`)
    /** @type {PromiseWithResolvers<string>} */
    const result = Promise.withResolvers()
    next.resolve({ name, input, id: `toolu_${index + 1}`, resolve: result.resolve })
    const value = await Promise.race([result.promise, stopped.promise])
    if (value instanceof Error) {
      throw value
    }
    return value
  }
  try {
    assert.match(
      await call('session_identify', { kind: 'mcp-session', name: 'Claude', repo: cwd }),
      /identified:/,
    )
    console.log('Claude Code identified through its own HTTP MCP connection')
    await run({ call })
  } finally {
    clearTimeout(deadline)
    next.resolve(null)
    server.close()
    server.closeAllConnections()
    child.kill()
    const terminate = setTimeout(() => child.kill('SIGKILL'), 3000)
    try {
      await exit
    } finally {
      clearTimeout(terminate)
    }
  }
}
