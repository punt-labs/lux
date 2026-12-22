// Optional cross-host proof. A loopback provider scripts Claude Code's tool
// calls. The CLI owns the real MCP handshake, tool requests and results.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { join } from 'node:path'

const tools = ['session_identify', 'session_ls', 'scene_show', 'scene_update', 'scene_inspect', 'scene_ls',
  'menu_set', 'menu_ls', 'topic_subscribe', 'topic_recv'].map(name => `mcp__lux__${name}`)

function complete(res, model, index, block) {
  res.writeHead(200, { 'Content-Type': 'text/event-stream' })
  function send(type, data) { res.write(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`) }
  send('message_start', { message: { id: `msg_${index}`, type: 'message', role: 'assistant', content: [],
    model, stop_reason: null, stop_sequence: null, usage: { input_tokens: 1, output_tokens: 1 } } })
  send('content_block_start', { index: 0, content_block: { ...block, input: {} } })
  send('content_block_delta', { index: 0, delta: { type: 'input_json_delta', partial_json: JSON.stringify(block.input) } })
  send('content_block_stop', { index: 0 })
  send('message_delta', { delta: { stop_reason: 'tool_use', stop_sequence: null }, usage: { output_tokens: 10 } })
  send('message_stop', {})
  res.end()
}

export async function withClaude(url, cwd, run) {
  const home = join(cwd, '..')
  const stopped = Promise.withResolvers()
  stopped.promise.catch(() => {})
  let index = 0
  let next = Promise.withResolvers()
  let pending
  const server = createServer(async (req, res) => {
    if (req.method !== 'POST' || req.url.split('?')[0] !== '/v1/messages') return res.writeHead(404).end()
    try {
      let body = ''
      for await (const chunk of req) body += chunk
      const { messages, tools: catalog, model } = JSON.parse(body)
      const names = catalog?.map(t => t.name) ?? []
      if (!names.includes('mcp__lux__scene_show')) throw Error('Claude Code did not discover the private Lux tools')
      if (pending) {
        const result = messages.at(-1).content.find(part => part.tool_use_id === pending.id)
        assert.ok(result && !result.is_error, `Claude Code failed to execute ${pending.name}`)
        const text = typeof result.content === 'string' ? result.content : result.content.map(p => p.text).join('')
        const prior = pending
        pending = undefined
        next = Promise.withResolvers()
        const value = text.startsWith('{') ? JSON.parse(text).result : undefined
        prior.resolve(value === undefined ? text : typeof value === 'string' ? value : JSON.stringify(value))
      }
      const task = await next.promise
      if (!task) return res.end()
      pending = task
      assert.ok(names.includes(task.name), `Tool missing: ${task.name}`)
      complete(res, model, ++index, { type: 'tool_use', name: task.name, input: task.input, id: task.id })
    } catch (error) { stopped.reject(error); res.writeHead(500).end() }
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const child = spawn('claude', ['--bare', '--print', '--strict-mcp-config', '--no-session-persistence',
    '--model', 'claude-sonnet-4-6', '--mcp-config', JSON.stringify({ mcpServers: { lux: { type: 'http', url } } }),
    '--allowedTools', tools.join(','), '--', 'Exercise the local Lux fixture.'], {
    cwd, env: { PATH: process.env.PATH, HOME: home, CLAUDE_CONFIG_DIR: join(home, '.claude'),
      ANTHROPIC_BASE_URL: `http://127.0.0.1:${server.address().port}`, ANTHROPIC_API_KEY: 'fixture',
      ENABLE_TOOL_SEARCH: 'false', CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1' },
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  child.stderr.resume()
  const exit = once(child, 'exit')
  exit.then(([code]) => stopped.reject(Error(`Claude Code exited: ${code}`)), stopped.reject)
  const deadline = setTimeout(() => stopped.reject(Error('Claude Code fixture timeout')), 90000)
  async function call(op, input = {}) {
    deadline.refresh()
    const name = `mcp__lux__${op}`
    assert.ok(tools.includes(name), `Fixture has no permission for ${name}`)
    const result = Promise.withResolvers()
    next.resolve({ name, input, id: `toolu_${index + 1}`, resolve: result.resolve })
    return Promise.race([result.promise, stopped.promise])
  }
  try {
    assert.match(await call('session_identify', { kind: 'mcp-session', name: 'Claude', repo: cwd }), /identified:/)
    console.log('Claude Code identified through its own HTTP MCP connection')
    await run({ call })
  } finally {
    clearTimeout(deadline)
    next.resolve(null)
    server.close()
    server.closeAllConnections()
    child.kill()
    const terminate = setTimeout(() => child.kill('SIGKILL'), 3000)
    try { await exit } finally { clearTimeout(terminate) }
  }
}
