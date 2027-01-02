/**
 * `lux doctor` passes the CLI version as argv[2] and an inventory on stdin. Emit one
 * status per line. Never print registry data or parser errors: both may
 * contain credentials. This script ships in the wheel without npm modules.
 */
import { readFileSync, lstatSync, realpathSync, readlinkSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, dirname, basename, resolve } from 'node:path'

const [, , version] = process.argv
if (process.argv.length !== 3 || !version || !/^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?$/.test(version)) {
  process.exit(2)
}
/** @param {boolean} ok @param {string} label @param {string} repair */
const report = (ok, label, repair) => console.log(ok ? `ok ${label}` : `fail ${label}: ${repair}`)
/** @param {string} message */
const info = (message) => console.log(`info ${message}`)
/** An advisory check never fails the run: the installation works without it.
 * @param {boolean} ok @param {string} label @param {string} note
 */
const advise = (ok, label, note) => (ok ? report(true, label, note) : info(`${label}: ${note}`))

/** @typedef {Record<string, unknown>} Row */
/** @param {unknown} value @returns {value is Row} */
function isRow(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** @param {unknown} value */
function row(value) {
  if (!isRow(value)) {
    throw Error('Expected an object')
  }
  return value
}

/** @param {unknown} value @returns {Row[]} */
function rows(value) {
  if (!Array.isArray(value)) {
    throw Error('Expected a list')
  }
  /** @type {unknown[]} */
  const items = value
  return items.map(row)
}

/** @param {unknown} value */
function text(value) {
  if (typeof value !== 'string') {
    throw Error('Expected text')
  }
  return value
}

/** @param {unknown} value @returns {unknown} */
function parse(value) {
  return JSON.parse(text(value))
}

/** Compare the loaded path with the receipt, discovery link and wheel digest.
 * Only report the source category; paths may contain private checkout names.
 * @param {string} folder
 * @param {Row[]} sources
 */
function sourceMatches(folder, sources) {
  const store = join(homedir(), '.local/share/punt-labs')
  const receipt = join(store, 'lux/registrations/opencode')
  const config =
    process.env.OPENCODE_CONFIG_DIR ||
    join(process.env.XDG_CONFIG_HOME || join(homedir(), '.config'), 'opencode')
  // Each release has its own link name. Releases up to 0.40.0 used punt-lux.
  const plugins = join(config, 'plugins')
  const found = resolve(folder)
  const named =
    dirname(found) === resolve(plugins) && /^punt-lux-[\w.+-]+-[a-f0-9]{64}$/.test(basename(found))
  const link = named ? found : join(plugins, 'punt-lux')
  try {
    const stat = lstatSync(receipt, { throwIfNoEntry: false })
    const manual = sources.some(({ info }) => {
      const plugins = row(info ?? {}).plugins
      return Array.isArray(plugins) && plugins.includes(folder)
    })
    const managed = stat && (!manual || resolve(folder) === resolve(link))
    if (!managed) {
      if (resolve(folder) === resolve(link)) {
        return false
      }
      const pinned = dirname(resolve(folder)) === join(store, 'lux-opencode')
      info(
        pinned
          ? 'OpenCode source: manual version pin. Remove the pin and run sh install.sh --plugins opencode for managed upgrades.'
          : 'OpenCode source: manual registration.',
      )
      if (!pinned) {
        return true
      }
    } else if (!stat?.isFile()) {
      return false
    }
    const target = realpathSync(folder)
    const manifest = row(
      parse(readFileSync(join(import.meta.dirname, '../installation/bundles.json'), 'utf8')),
    )
    const digest = text(manifest.opencode)
    if (
      !/^[a-f0-9]{64}$/.test(digest) ||
      dirname(target) !== realpathSync(join(store, 'lux-opencode')) ||
      basename(target) !== `${version}-${digest}`
    ) {
      return false
    }
    if (managed) {
      const recorded = readFileSync(receipt, 'utf8')
      if (readlinkSync(link) !== recorded || realpathSync(link) !== target) {
        return false
      }
      info('OpenCode source: managed plugins/punt-lux link matches the installed wheel.')
    }
    return true
  } catch {
    return false
  }
}

/** Check the checkout's registration before contacting the Hub.
 * @param {Row} registry
 */
function registration(registry) {
  /** Older hosts return bare lists. Scoped replies must match this checkout.
   * @param {'config.get'|'plugin.list'|'skill.list'|'command.list'|'mcp.list'} name
   */
  function api(name) {
    const response = parse(registry[name])
    if (Array.isArray(response)) {
      return rows(response)
    }
    const envelope = row(response)
    if (row(envelope.location).directory !== process.cwd()) {
      throw Error('Wrong location')
    }
    return rows(envelope.data)
  }
  const sources = api('config.get')
  const endpoint = new URL(process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp')
  const conflict = sources.some(({ info }) => {
    const mcp = row(row(info ?? {}).mcp ?? {})
    const lux = row(mcp.servers ?? mcp).lux
    if (lux === undefined) {
      return false
    }
    const existing = row(lux)
    return (
      existing.disabled !== true &&
      (existing.type !== 'remote' ||
        existing.url !== endpoint.href ||
        existing.headers ||
        existing.oauth)
    )
  })
  report(
    !conflict,
    'OpenCode configuration',
    'remove the manual Lux MCP entry before enabling the native plugin',
  )
  if (conflict) {
    return false
  }
  const plugins = api('plugin.list').filter((plugin) => plugin.id === 'lux')
  const plugin = plugins[0]
  const active =
    plugins.length === 1 && plugin !== undefined && row(plugin.state).status === 'active'
  report(
    active,
    'OpenCode registration',
    'run sh install.sh --plugins opencode, then opencode service restart',
  )
  if (!active) {
    return false
  }
  const folder = text(row(plugin.source).path)
  if (!sourceMatches(folder, sources)) {
    report(
      false,
      'OpenCode installation source',
      'check opencode plugin list, run sh install.sh --plugins opencode and /reload',
    )
    return false
  }
  /** @param {string} path */
  const read = (path) => readFileSync(join(folder, path), 'utf8')
  const pkg = row(parse(read('package.json')))
  report(
    pkg.name === '@punt-labs/lux-opencode' && pkg.version === version,
    `Lux plugin version ${version}`,
    'run sh install.sh --plugins opencode for matching CLI and plugin versions',
  )
  const features = row(plugin.features ?? {})
  report(
    features.server === true && features.rpc === true && features.tui === true,
    'Server, terminal and RPC',
    'reinstall the complete native plugin',
  )
  // Inspect the JSON literal without executing code from the installation.
  const literal = read('src/commands.generated.ts').match(
    /^export const catalog = (\{[\s\S]*\}) as const\s*$/m,
  )
  const catalog = row(parse(literal?.[1]))
  report(
    Object.keys(catalog).length === 28 &&
      isRow(catalog['scene-show']) &&
      !!row(pkg.exports)['./tui'],
    '28 packaged native commands',
    'reinstall the matching Lux release',
  )
  const skills = api('skill.list')
    .map((s) => text(s.name))
    .filter((name) => name.startsWith('lux/'))
  const commands = new Set(api('command.list').map((c) => text(c.name)))
  // An unusable list leaves this empty, which fails the check and no other.
  /** @type {Set<string>} */
  let packaged = new Set()
  try {
    const list = read('src/skills.generated.ts').match(/^export const skills = (\[[\s\S]*\])\s*$/m)
    packaged = new Set(rows(parse(list?.[1])).map((s) => text(s.name)))
  } catch {
    // Parser errors may quote the file, so they are never printed.
  }
  // Equal sizes with every packaged name present also rules out duplicates.
  report(
    skills.length === packaged.size &&
      packaged.has('lux/elements') &&
      [...packaged].every((name) => skills.includes(name) && commands.has(name)),
    `${packaged.size || ''} OpenCode skills and slash commands`.trimStart(),
    'remove duplicate Lux skills paths and /reload, or reinstall the matching Lux release',
  )
  const servers = api('mcp.list').filter((s) => s.name === 'lux')
  const connected = servers.length === 1 && row(servers[0]?.status).status === 'connected'
  report(connected, 'OpenCode Lux MCP connection', 'check opencode mcp list and lux hub status')
  info('Permissions: OpenCode asks per operation. Check the lux policy in this conversation.')
  info('Session owner: unknown outside the conversation. Use /lux/refresh in the target session.')
  info(
    'Event delivery: manual receive available when connected. Check wake status in the Lux sidebar. This check consumes no input.',
  )
  return connected
}

/** Use a separate loopback session for discovery and ping. Never drain user
 * events. Bound cleanup separately so a timed-out request can still release it.
 */
async function hub() {
  const url = new URL(process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp')
  if (
    url.protocol !== 'http:' ||
    !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
    url.pathname !== '/mcp' ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw Error('Invalid endpoint')
  }
  const headers = new Headers({
    Accept: 'application/json, text/event-stream',
    'Content-Type': 'application/json',
  })
  const signal = AbortSignal.timeout(12000)
  let id = 0
  /** @param {'initialize'|'notifications/initialized'|'tools/list'|'tools/call'} method @param {Row} params */
  async function rpc(method, params) {
    const notify = method === 'notifications/initialized'
    const body = JSON.stringify({ jsonrpc: '2.0', ...(!notify && { id: ++id }), method, params })
    const res = await fetch(url, { method: 'POST', headers, body, signal, redirect: 'error' })
    if (!res.ok) {
      await res.body?.cancel()
      throw Error('Hub unavailable')
    }
    const session = res.headers.get('mcp-session-id')
    if (method === 'initialize' && session) {
      headers.set('mcp-session-id', session)
    }
    if (notify) {
      await res.body?.cancel()
      return
    }
    const raw = await res.text()
    const reply = row(
      parse(
        raw.trimStart().startsWith('{')
          ? raw
          : raw
              .split(/\r?\n/)
              .find((line) => line.startsWith('data:'))
              ?.slice(5),
      ),
    )
    if (reply.id !== id || 'error' in reply) {
      throw Error('Invalid response')
    }
    return row(reply.result)
  }
  try {
    await rpc('initialize', {
      protocolVersion: '2025-06-18',
      capabilities: {},
      clientInfo: { name: 'lux-doctor', version },
    })
    await rpc('notifications/initialized', {})
    console.log(`ok Lux endpoint ${url.href}`)
    const tools = new Set(rows((await rpc('tools/list', {}))?.tools).map((t) => text(t.name)))
    const expected =
      'callback_pending callback_register display_info display_screenshot enablement error_ls event_ls frame_end frame_ls frame_remove menu_ls menu_set ping scene_clear scene_clear_all scene_inspect scene_ls scene_show scene_table scene_update service_ls service_register session_identify session_ls show_outcome status topic_publish topic_recv topic_subscribe topic_unsubscribe'.split(
        ' ',
      )
    report(
      expected.every((t) => tools.has(t)),
      '30 Hub tools',
      'upgrade the Hub to match the plugin',
    )
    const ping = await rpc('tools/call', { name: 'ping', arguments: {} })
    const message = rows(ping?.content ?? [])[0]?.text
    // Only a closed window is normal. A Display that is up but silent or broken
    // answers `timeout` or `error: <reason>`, and still fails.
    const closed =
      ping?.isError === true && typeof message === 'string' && /(?:^|: )not running$/.test(message)
    if (closed) {
      info('Display response: the Display is closed. Run lux display start to open its window.')
    } else {
      report(
        !ping?.isError && typeof message === 'string' && message.startsWith('pong'),
        'Display response',
        'the Display is running but not answering. Run lux display restart',
      )
    }
  } finally {
    if (headers.has('mcp-session-id')) {
      const warning = 'Could not confirm cleanup of the temporary diagnostic session.'
      try {
        const result = await fetch(url, {
          method: 'DELETE',
          headers,
          redirect: 'error',
          signal: AbortSignal.timeout(2000),
        })
        await result.body?.cancel()
        if (!result.ok) {
          info(warning)
        }
      } catch {
        info(warning)
      }
    }
  }
}

try {
  const registry = row(parse(readFileSync(0, 'utf8')))
  advise(
    /^(?:opencode )?v?2\.6\.(?:4|6)$/.test(text(registry.version)),
    'OpenCode compatibility',
    'this OpenCode release is untested. Lux is tested with 2.6.4 and 2.6.6.',
  )
  if (registration(registry)) {
    await hub().catch(() =>
      report(false, 'Lux endpoint', 'check LUX_OPENCODE_URL and lux hub status'),
    )
  }
} catch {
  report(false, 'OpenCode registry', 'check opencode plugin list, the package files and /reload')
}
