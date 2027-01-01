import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:net'
import {
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs'
import { basename, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { executable } from '../../scripts/executable.ts'

const repo = resolve(import.meta.dirname, '../../../..')

/** Use real uv, Lux and OpenCode. The demo stack owns the services; trap
 * registration and restart before either can reach the user's service manager.
 * @param {string} wheels @param {string} home @param {string} endpoint
 * @param {string} [socket]
 */
export async function installProduct(wheels, home, endpoint, socket) {
  const url = new URL(endpoint)
  assert.equal(url.hostname, '127.0.0.1')
  assert.ok(url.port && url.port !== '8430')
  assert.notEqual(realpathSync(home), process.env.HOME)
  const bin = mkdtempSync(join(home, 'installer-'))
  const config = join(home, '.config/opencode/opencode.json')
  mkdirSync(join(home, '.config/opencode'), { recursive: true })
  if (!readdirSync(join(home, '.config/opencode')).includes('opencode.json')) {
    writeFileSync(config, '{"plugins":[]}\n', { flag: 'wx' })
  }
  const before = readFileSync(config)
  const constraints = join(bin, 'wheels.txt')
  const files = readdirSync(wheels)
  const pins = ['punt_lux', 'punt_lux_client', 'punt_lux_files', 'punt_service'].map((name) => {
    const matches = files.filter((file) => file.startsWith(name + '-') && file.endsWith('.whl'))
    assert.equal(matches.length, 1, `Expected one ${name} wheel in ${wheels}`)
    return `${name} @ ${pathToFileURL(resolve(wheels, String(matches[0]))).href}`
  })
  writeFileSync(constraints, pins.join('\n') + '\n')
  /** @param {string} name @param {string} body */
  const shim = (name, body) =>
    writeFileSync(join(bin, name), `#!/bin/sh\nset -eu\n${body}\n`, { mode: 0o700 })
  symlinkSync(realpathSync(join(repo, '.venv/bin/python')), join(bin, 'python3'))
  symlinkSync(process.execPath, join(bin, 'node'))
  symlinkSync(executable('git'), join(bin, 'git'))
  symlinkSync('/usr/bin/grep', join(bin, 'grep'))
  symlinkSync(executable('sleep'), join(bin, 'sleep'))
  symlinkSync(executable('opencode'), join(bin, 'opencode'))
  // Make the first health probe miss so the real installer must retry.
  shim(
    'curl',
    `test "$*" = '-fs --max-time 3 http://127.0.0.1:8430/health' || exit 2
    if [ ! -f "$FIXTURE_BIN/probed" ]; then : > "$FIXTURE_BIN/probed"; exit 7; fi
    exec "$CURL" -fs --max-time 3 "$HEALTH"`,
  )
  shim('pgrep', 'test "$UPGRADE" = yes')
  shim(
    'uv',
    `case "$*" in
    'tool dir --bin') echo "$FIXTURE_BIN" ;;
    'tool dir') echo "$UV_TOOL_DIR" ;;
    'tool install '*) exec "$UV" "$@" ;;
    *) exit 2 ;;
  esac`,
  )
  shim(
    'lux',
    `case "$*" in
    'hub install'|'display install'|'hub restart'|'display restart') echo "$*" >> "$FIXTURE_BIN/services" ;;
    'install --help'|'install --plugins opencode --non-interactive'|'version'|'doctor --host opencode') exec "$UV_TOOL_BIN_DIR/lux" "$@" ;;
    *) exit 2 ;;
  esac`,
  )
  shim(
    'lux-files',
    `test "$*" = 'upgrade --within 60' || exit 2
    echo "files upgrade" >> "$FIXTURE_BIN/services"`,
  )
  const registration = join(home, '.local/share/punt-labs/lux/registrations/opencode')
  const upgrade = readdirSync(home).includes('tools')
  const env = {
    HOME: home,
    XDG_RUNTIME_DIR: bin,
    PATH: bin,
    FIXTURE_BIN: bin,
    UV: executable('uv'),
    UV_TOOL_DIR: join(home, 'tools'),
    UV_TOOL_BIN_DIR: join(home, 'bin'),
    UV_CONSTRAINT: constraints,
    UV_PYTHON: join(bin, 'python3'),
    UV_NO_BUILD: '1',
    UV_CACHE_DIR: process.env.UV_CACHE_DIR,
    UV_OFFLINE: process.env.UV_OFFLINE,
    UV_HTTP_TIMEOUT: '15',
    CURL: executable('curl'),
    HEALTH: new URL('/health', url).href,
    UPGRADE: upgrade ? 'yes' : 'no',
    LUX_OPENCODE_URL: endpoint,
    LUX_SOCKET: socket,
    OPENCODE_DISABLE_MODELS_FETCH: '1',
    PUNT_TELEMETRY: 'off',
    NO_COLOR: '1',
  }
  /** @param {...string} args */
  const service = (...args) =>
    execFileSync(executable('opencode'), ['service', ...args], {
      cwd: home,
      env,
      encoding: 'utf8',
      timeout: 15000,
    })
  assert.equal(service('status').trim(), 'stopped')
  const reservation = createServer().listen(0, '127.0.0.1')
  await once(reservation, 'listening')
  const address = reservation.address()
  reservation.close()
  assert.ok(address && typeof address !== 'string')
  service('set', 'port', String(address.port))
  let output
  try {
    output = execFileSync('/bin/sh', [join(repo, 'install.sh'), '--plugins', 'opencode'], {
      cwd: home,
      encoding: 'utf8',
      timeout: 150000,
      env,
      stdio: ['ignore', 'pipe', 'inherit'],
    })
  } finally {
    if (service('status').trim() !== 'stopped') {
      service('stop')
    }
  }
  assert.match(output, /luxd running/)
  assert.match(output, /OpenCode registration/)
  assert.match(output, /0 failed/)
  assert.match(output, /lux is ready!/)
  assert.deepEqual(readFileSync(config), before)
  const target = readFileSync(registration, 'utf8')
  const plugins = join(home, '.config/opencode/plugins')
  const links = readdirSync(plugins).filter((name) => name.startsWith('punt-lux'))
  assert.deepEqual(links, ['punt-lux-' + basename(target)])
  assert.equal(realpathSync(join(plugins, 'punt-lux-' + basename(target))), target)
  assert.deepEqual(
    readFileSync(join(bin, 'services'), 'utf8').trim().split('\n'),
    upgrade
      ? ['hub install', 'hub restart', 'display install', 'display restart', 'files upgrade']
      : ['hub install', 'display install', 'files upgrade'],
  )
  console.log(
    `install.sh --plugins opencode: ${upgrade ? 'upgrade' : 'fresh install'} passed doctor, discovery and config checks`,
  )
}
