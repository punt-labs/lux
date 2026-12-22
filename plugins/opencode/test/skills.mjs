// Run against a packed installation with a loopback provider and no live Hub.
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { OpenCode } from '@opencode/client'
import { skills } from '../src/skills.generated.ts'

const home = mkdtempSync(join(tmpdir(), 'lux-skills-'))
const env = { HOME: home, PATH: process.env.PATH, OPENCODE_DISABLE_MODELS_FETCH: '1',
  LUX_OPENCODE_URL: 'http://127.0.0.1:1/mcp', PROBE_API_KEY: 'fake' }
const options = { env, cwd: home, encoding: 'utf8', timeout: 180000 }

function install() {
  const source = resolve(process.env.LUX_PLUGIN_SOURCE ?? join(import.meta.dirname, '..'))
  const [{ filename, name }] = JSON.parse(execFileSync('npm', ['pack', source, '--ignore-scripts', '--json'], options))
  execFileSync('npm', ['install', '--prefix', home, '--prefer-offline', '--no-audit', '--no-fund',
    '--ignore-scripts', join(home, filename)], options)
  return join(home, 'node_modules', name)
}

async function verify(client, directory) {
  const location = { directory }
  const request = { signal: AbortSignal.timeout(60000) }
  for (;;) {
    const plugins = (await client.plugin.list({ location }, request)).data
    const plugin = plugins.find(p => p.id === 'lux')
    if (plugin?.state.status === 'active') break
    if (plugin?.state.status === 'failed') assert.fail(JSON.stringify(plugin.state))
    await delay(100, undefined, request)
  }
  const registry = (await client.skill.list({ location }, request)).data.filter(s => s.name.startsWith('lux/'))
  assert.deepEqual(registry.map(s => s.name).sort(), skills.map(s => s.name))
  const commands = (await client.command.list({ location }, request)).data.filter(c => c.name.startsWith('lux/'))
  assert.deepEqual(commands.map(c => c.name).sort(), skills.map(s => s.name))
  for (const { name, description, content } of skills) {
    const entry = registry.find(s => s.name === name)
    assert.equal(entry.description, description)
    assert.equal(entry.content, content)
    assert.equal(commands.find(c => c.name === name).description, description)
    const { id: sessionID } = await client.session.create({ location, title: name }, request)
    const text = name === 'lux/elements' ? '' : `input-${randomUUID()}`
    await client.session.command({ sessionID, name, text }, request)
    await client.experimental.session.wait({ sessionID }, request)
    assert.ok(turns.some(turn => turn.includes(text || `Use /${name}`) && turn.includes(JSON.stringify(content).slice(1, -1))),
      `Missing arguments or skill body for /${name}`)
    turns.length = 0
  }
  console.log(`${directory}: verified ${skills.length} skill descriptions, bodies and slash invocations`)
  if (process.argv.includes('--tui')) {
    const { id } = await client.session.create({ location, title: 'Skill picker' }, request)
    await terminal(directory, id)
  }
}

async function terminal(cwd, id) {
  const socket = `lux-${randomUUID()}`
  const tmux = (...args) => execFileSync('tmux', ['-L', socket, '-f', '/dev/null', ...args], {
    env: { ...env, TERM: 'xterm-256color' }, cwd, encoding: 'utf8', timeout: 5000,
  })
  const screen = () => tmux('capture-pane', '-p')
  const signal = AbortSignal.timeout(30000)
  tmux('new-session', '-d', '-x', '150', '-y', '40', 'opencode', '--standalone', '--session', id)
  try {
    // The footer appears before the session is ready to accept keystrokes.
    while (!screen().includes('Build · Test Probe') || !/MCP server failed: lux|lux\s+Error/.test(screen())) {
      await delay(100, undefined, { signal })
    }
    tmux('send-keys', '/lux')
    while (!screen().includes('Show or change Lux')) await delay(100, undefined, { signal })
    tmux('send-keys', '/elements')
    while (!screen().includes('Reference for the Lux')) await delay(100, undefined, { signal })
    tmux('send-keys', 'Enter')
    while (screen().includes('Reference for the Lux')) await delay(100, undefined, { signal })
    tmux('send-keys', 'Explain frame ownership', 'Enter')
    while (!screen().includes('Probe complete')) await delay(100, undefined, { signal })
    assert.ok(turns.some(turn => turn.includes('Explain frame ownership') && turn.includes('# /lux/elements')))
    console.log('Terminal /lux/elements: Probe complete')
  } catch (error) {
    console.error(screen())
    throw error
  } finally { tmux('kill-server') }
}

const turns = []
const provider = createServer(async (req, res) => {
  if (req.url !== '/v1/chat/completions') return res.writeHead(404).end()
  let raw = ''
  for await (const chunk of req) raw += chunk
  const { model, messages } = JSON.parse(raw)
  turns.push(JSON.stringify(messages))
  res.writeHead(200, { 'Content-Type': 'text/event-stream' })
  const delta = { role: 'assistant', content: 'Probe complete' }
  const chunk = { id: 'probe', object: 'chat.completion.chunk', created: 1, model,
    choices: [{ index: 0, delta, finish_reason: 'stop' }] }
  res.end(`data: ${JSON.stringify(chunk)}\n\ndata: [DONE]\n\n`)
})
let child
try {
  const plugin = process.argv[2] && process.argv[2] !== '--tui' ? resolve(process.argv[2]) : install()
  provider.listen(0, '127.0.0.1')
  await once(provider, 'listening')
  const config = join(home, '.config/opencode')
  mkdirSync(config, { recursive: true })
  writeFileSync(join(config, 'opencode.json'), JSON.stringify({ plugins: [plugin], model: 'probe/test',
    providers: { probe: { name: 'Probe', package: '@opencode/ai/providers/openai-compatible',
      env: ['PROBE_API_KEY'], settings: { baseURL: `http://127.0.0.1:${provider.address().port}/v1` },
      models: { test: { name: 'Test' } } } } }))
  const main = join(home, 'main')
  const linked = join(home, 'linked')
  execFileSync('git', ['init', '-q', main], options)
  execFileSync('git', ['-C', main, '-c', 'user.name=Probe', '-c', 'user.email=probe@example.invalid',
    'commit', '-qm', 'Initial', '--allow-empty'], options)
  execFileSync('git', ['-C', main, 'worktree', 'add', '-q', '--detach', linked], options)
  for (const dir of [main, linked]) {
    const markers = join(dir, '.punt-labs/local/lux')
    mkdirSync(markers, { recursive: true })
    writeFileSync(join(markers, 'enabled'), '')
  }
  child = spawn('opencode', ['serve', '--hostname', '127.0.0.1', '--port', '0'], { env, cwd: main })
  let output = ''
  for (const stream of [child.stdout, child.stderr]) stream.on('data', chunk => { output += chunk })
  const signal = AbortSignal.timeout(60000)
  while (!output.match(/server password \S+/) || !output.match(/http:\/\/127\.0\.0\.1:\d+/)) {
    assert.equal(child.exitCode, null, 'private server exited during startup')
    await delay(50, undefined, { signal })
  }
  const baseUrl = output.match(/http:\/\/127\.0\.0\.1:\d+/)[0]
  const password = output.match(/server password (\S+)/)[1]
  const client = OpenCode.make({ baseUrl, headers: {
    Authorization: `Basic ${Buffer.from(`opencode:${password}`).toString('base64')}`,
  } })
  await verify(client, main)
  await verify(client, linked)
} finally {
  provider.close()
  provider.closeAllConnections()
  if (child?.pid && child.exitCode === null && !child.signalCode) {
    const exit = once(child, 'exit')
    child.kill()
    setTimeout(() => child.kill('SIGKILL'), 3000).unref()
    await exit
  }
  rmSync(home, { recursive: true, force: true })
}
