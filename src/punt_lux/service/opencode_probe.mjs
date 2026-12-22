// Only fixed diagnostic text crosses stdout. Host configuration can contain secrets.
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const [, , version] = process.argv
if (process.argv.length !== 3 || !/^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?$/.test(version)) process.exit(2)
const report = (ok, label, repair) => console.log(ok ? `ok ${label}` : `fail ${label}: ${repair}`)
const info = message => console.log(`info ${message}`)
const run = (...args) => execFileSync('opencode', args, {
  encoding: 'utf8', timeout: 10000, maxBuffer: 8388608, stdio: ['ignore','pipe','pipe'],
}).trim()
function api(name) {
  const response = JSON.parse(run('api', name, '-H', `x-opencode-directory:${encodeURIComponent(process.cwd())}`))
  if (Array.isArray(response)) return response
  if (response.location?.directory !== process.cwd()) throw Error('Wrong location')
  return response.data
}

// A cold server answers registry reads while it is still loading plugins.
// Bound retries and never retry mutations or an explicit failure.
async function registry(name, ready) {
  const deadline = Date.now() + 6000
  let rows = api(name)
  while (!ready(rows) && Date.now() < deadline) {
    await delay(200)
    rows = api(name)
  }
  return rows
}

async function registration() {
  const sources = api('config.get')
  const endpoint = new URL(process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp')
  const conflict = sources.some(({ info }) => {
    const existing = (info?.mcp?.servers ?? info?.mcp)?.lux
    return existing && (existing.disabled || existing.type !== 'remote' ||
      existing.url !== endpoint.href || existing.headers || existing.oauth)
  })
  report(!conflict, 'OpenCode configuration', 'remove the manual Lux MCP entry before enabling the native plugin')
  if (conflict) return false
  const loaded = await registry('plugin.list', rows => rows.some(p => p.id === 'lux' && ['active','failed'].includes(p.state.status)))
  const plugins = loaded.filter(plugin => plugin.id === 'lux')
  const plugin = plugins[0]
  const active = plugins.length === 1 && plugin.state.status === 'active'
  report(active, 'OpenCode registration', 'run lux install --plugins opencode and /reload')
  if (!active) return false
  const folder = plugin.source.path
  const read = path => readFileSync(join(folder, path), 'utf8')
  const pkg = JSON.parse(read('package.json'))
  report(pkg.name === '@punt-labs/lux-opencode' && pkg.version === version,
    `Lux plugin version ${version}`, 'install the matching plugin and CLI together')
  report(plugin.features?.server && plugin.features?.rpc && plugin.features?.tui,
    'Server, terminal and RPC', 'reinstall the complete native plugin')
  const catalog = JSON.parse(read('src/commands.generated.ts').split('export const catalog = ')[1].split(' as const')[0])
  report(Object.keys(catalog).length === 28 && !!catalog['scene-show'] && !!pkg.exports['./tui'],
    '28 packaged native commands', 'reinstall the matching Lux release')
  const skills = api('skill.list').filter(s => s.name.startsWith('lux/'))
  const commands = new Set(api('command.list').map(c => c.name))
  report(skills.length === 12 && skills.some(s => s.name === 'lux/elements') && skills.every(s => commands.has(s.name)),
    '12 OpenCode skills and slash commands', 'remove duplicate Lux skills paths and /reload')
  const inventory = await registry('mcp.list', rows => rows.some(s => s.name === 'lux' && ['connected','failed','disabled'].includes(s.status.status)))
  const servers = inventory.filter(s => s.name === 'lux')
  const connected = servers.length === 1 && servers[0].status.status === 'connected'
  report(connected, 'OpenCode Lux MCP connection', 'check opencode mcp list and lux hub status')
  info('Permissions: OpenCode asks per operation. Check the lux policy in this conversation.')
  info('Session attribution: run /lux/ping and /lux/session-ls in the target conversation.')
  info('Event delivery: use /lux/topic-recv to read queued events. This check consumes none.')
  return connected
}

async function hub() {
  const url = new URL(process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp')
  if (url.protocol !== 'http:' || !['127.0.0.1','localhost','[::1]'].includes(url.hostname) ||
      url.pathname !== '/mcp' || url.username || url.password || url.search || url.hash) throw Error('Invalid endpoint')
  const headers = { Accept: 'application/json, text/event-stream', 'Content-Type': 'application/json' }
  const signal = AbortSignal.timeout(12000)
  let id = 0
  async function rpc(method, params, notify = false) {
    const body = JSON.stringify({jsonrpc:'2.0', ...(!notify && {id:++id}), method, params})
    const res = await fetch(url, {method:'POST',headers,body,signal,redirect:'error'})
    if (!res.ok) throw Error('Hub unavailable')
    if (method === 'initialize' && res.headers.has('mcp-session-id')) headers['mcp-session-id'] = res.headers.get('mcp-session-id')
    if (notify) { await res.body?.cancel(); return }
    const raw = await res.text()
    const reply = JSON.parse(raw.startsWith('{') ? raw : raw.split(/\r?\n/).find(line=>line.startsWith('data:')).slice(5))
    if (!reply.result || reply.id !== id) throw Error('Invalid response')
    return reply.result
  }
  try {
    await rpc('initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'lux-doctor',version}})
    await rpc('notifications/initialized',{},true)
    report(true, `Lux endpoint ${url.href}`)
    const tools = new Set((await rpc('tools/list',{})).tools.map(t => t.name))
    const expected = 'callback_pending callback_register display_info display_screenshot enablement error_ls event_ls frame_end frame_ls frame_remove menu_ls menu_set ping scene_clear scene_clear_all scene_inspect scene_ls scene_show scene_table scene_update service_ls service_register session_identify session_ls show_outcome status topic_publish topic_recv topic_subscribe topic_unsubscribe'.split(' ')
    report(expected.every(t=>tools.has(t)), '30 Hub tools', 'upgrade the Hub to match the plugin')
    const ping = await rpc('tools/call',{name:'ping',arguments:{}})
    report(!ping.isError && ping.content?.[0]?.text?.startsWith('pong'), 'Display response', 'run lux display status and lux display start')
  } finally {
    if (headers['mcp-session-id']) await fetch(url,{method:'DELETE',headers,redirect:'error',signal:AbortSignal.timeout(2000)}).catch(()=>info('Could not confirm cleanup of the temporary diagnostic session.'))
  }
}

try {
  report(/^(?:opencode )?v?2\.6\.4$/.test(run('--version')), 'OpenCode compatibility', 'use the tested OpenCode 2.6.4 release')
  if (await registration()) await hub().catch(()=>report(false,'Lux endpoint','check LUX_OPENCODE_URL and lux hub status'))
} catch {
  report(false, 'OpenCode registry', 'check opencode plugin list, the package files and /reload')
}
