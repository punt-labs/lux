import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdirSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { OpenCode } from '@opencode/client'

// Only the provider is scripted. A turn ends when OpenCode sends the tool
// result back to the model. Ignore title generation and earlier turns.
function reply(body, response, turns) {
  const i = body.messages.findLastIndex(m => m.role === 'user')
  const prompt = JSON.stringify(body.messages[i] ?? '')
  const auto = prompt.includes('Lux input is waiting') && turns.get('wake')
  const results = body.messages.slice(i + 1).filter(m => m.role === 'tool')
  if (auto && body.tools?.length) {
    auto.results = results.map(m => JSON.stringify(m.content))
    if (results.length === 1 && auto.results[0].includes(`event:${auto.topic}:`)) {
      turns.set('inspect', {name:'lux_scene_inspect', args:{scene_id:auto.scene_id}})
    }
  }
  const key = auto ? (results.length ? 'inspect' : 'wake') : prompt.match(/lux-turn-\d+/)?.[0]
  const turn = body.tools?.length && turns.get(key)
  const result = results[auto ? 1 : 0]
  const delta = { role: 'assistant' }
  if (turn && !result && !turn.sent) {
    if (turn.skill) turn.attached = JSON.stringify(body.messages).includes(`# /${turn.skill} `)
    turn.sent = true
    turn.names = body.tools.map(t => t.function.name)
    delta.tool_calls = [{ index: 0, type: 'function', id: `call_${key}`,
      function: { name: turn.name, arguments: JSON.stringify(turn.args) } }]
  } else {
    if (turn && result) turn.output = result.content
    delta.content = 'complete'
  }
  response.writeHead(200, { 'Content-Type': 'text/event-stream' })
  for (const choice of [{ delta, finish_reason: null },
    { delta: {}, finish_reason: delta.tool_calls ? 'tool_calls' : 'stop' }]) {
    const chunk = { id: `response_${key}`, object: 'chat.completion.chunk', created: 1,
      model: body.model, choices: [{ index: 0, ...choice }] }
    response.write(`data: ${JSON.stringify(chunk)}\n\n`)
  }
  response.end('data: [DONE]\n\n')
}

export async function withHost({ root, url, plugin, direct }, run) {
  const cwd = join(root, 'checkout')
  const markers = join(cwd, '.punt-labs/local/lux')
  mkdirSync(markers, { recursive: true })
  writeFileSync(join(markers, 'enabled'), '')
  const env = { PATH: process.env.PATH, HOME: root, OPENCODE_DISABLE_MODELS_FETCH: '1',
    PROBE_API_KEY: 'fake', LUX_OPENCODE_URL: url }
  if (direct) env.LUX_OPENCODE_DIRECT = '1'
  const options = { cwd, env }
  execFileSync('git', ['init', '-q'], options)
  execFileSync('git', ['-c', 'user.name=Probe', '-c', 'user.email=probe@example.invalid',
    'commit', '-qm', 'Initial', '--allow-empty'], options)
  const version = execFileSync('opencode', ['--version'], options).toString().trim()
  assert.match(version, /\bv?2\.6\.4\b/)
  const turns = new Map()
  const provider = createServer(async (req, res) => {
    if (req.url !== '/v1/chat/completions') return res.writeHead(404).end()
    let data = ''
    for await (const chunk of req) data += chunk
    reply(JSON.parse(data), res, turns)
  })
  provider.listen(0, '127.0.0.1')
  await once(provider, 'listening')
  let child
  try {
    const baseURL = `http://127.0.0.1:${provider.address().port}/v1`
    const wheel = plugin && process.env.LUX_TEST_CLI
    if (wheel) {
      execFileSync(wheel, ['install', '--plugins', 'opencode', '--non-interactive'], { ...options, timeout: 90000 })
    }
    const config = wheel ? {} : plugin ? { plugins: [plugin] } : { mcp: { servers: {
      lux: { type: 'remote', url, oauth: false, protocol: 'legacy', codemode: !direct },
    } } }
    writeFileSync(join(cwd, 'opencode.json'), JSON.stringify({ ...config, model: 'probe/test',
      providers: { probe: { name: 'Probe', package: '@opencode/ai/providers/openai-compatible',
        env: ['PROBE_API_KEY'], settings: { baseURL }, models: { test: { name: 'Test' } } } } }))
    child = spawn('opencode', ['serve', '--hostname', '127.0.0.1', '--port', '0'], options)
    let output = ''
    for (const stream of [child.stdout, child.stderr]) stream.on('data', chunk => { output += chunk })
    const startup = AbortSignal.timeout(90000)
    while (!output.match(/server password \S+/) || !output.match(/http:\/\/127\.0\.0\.1:\d+/)) {
      assert.equal(child.exitCode, null, 'private server exited during startup')
      await delay(50, undefined, { signal: startup })
    }
    const baseUrl = output.match(/http:\/\/127\.0\.0\.1:\d+/)[0]
    const password = output.match(/server password (\S+)/)[1]
    const client = OpenCode.make({ baseUrl, headers: {
      Authorization: `Basic ${Buffer.from(`opencode:${password}`).toString('base64')}`,
    } })
    const location = { directory: cwd }
    for (;;) {
      const plugins = (await client.plugin.list({ location }, { signal: startup })).data
      const active = !plugin || plugins.some(p => p.id === 'lux' && p.state.status === 'active')
      const lux = (await client.mcp.list({ location }, { signal: startup })).data.find(s => s.name === 'lux')
      if (active && lux?.status.status === 'connected') break
      await delay(100, undefined, { signal: startup })
    }
    async function session(title, effect = 'allow') {
      const permissions = [{ action: plugin ? 'lux' : '*', resource: '*', effect }]
      const { id } = await client.session.create({ title, location, permissions }, { signal: AbortSignal.timeout(90000) })
      async function call(tool, args = {}, interrupt, skill) {
        // The deliberate idle-lease wait and provider startup must not
        // consume the next turn's tool execution deadline.
        const signal = AbortSignal.timeout(90000)
        const text = `lux-turn-${turns.size}`
        const turn = direct ? { name: `lux_${tool}`, args } : {
          name: 'execute', args: { code: `return await tools.lux.${tool}(${JSON.stringify(args)})` },
        }
        turn.skill = skill
        turns.set(text, turn)
        if (skill) await client.session.command({ sessionID: id, name: skill, text }, { signal })
        else await client.session.prompt({ sessionID: id, text }, { signal })
        if (interrupt) {
          await interrupt()
          await client.session.interrupt({ sessionID: id }, { signal })
          await client.experimental.session.wait({ sessionID: id }, { signal })
          return
        }
        await client.experimental.session.wait({ sessionID: id }, { signal })
        assert.ok(turn.names?.includes(turn.name), `${turn.name} missing from ${turn.names}`)
        if (skill) assert.ok(turn.attached, `Provider did not see /${skill}`)
        assert.equal(typeof turn.output, 'string', `No ${tool} result in ${title}'s transcript`)
        if (!direct && turn.output.startsWith('{')) {
          const { result } = JSON.parse(turn.output)
          if (result !== undefined) return typeof result === 'string' ? result : JSON.stringify(result)
        }
        return turn.output
      }
      return { id, call, remove: () => client.session.remove({ sessionID: id }, { signal: AbortSignal.timeout(90000) }) }
    }
    async function crash() {
      const exit = once(child, 'exit')
      child.kill('SIGKILL')
      await exit
    }
    function expectWake(topic, scene_id) {
      const turn = {topic, scene_id, name:'lux_topic_recv', args:{timeout_seconds:0}, results:[]}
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
      setTimeout(() => child.kill('SIGKILL'), 3000).unref()
      await exit
    }
  }
}
