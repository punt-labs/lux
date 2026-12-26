import test from 'node:test'
import assert from 'node:assert/strict'
import {
  cpSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  writeFileSync,
  mkdirSync,
  existsSync,
  readlinkSync,
  realpathSync,
  rmSync,
  symlinkSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { spawn, spawnSync } from 'node:child_process'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'

const cli = resolve(process.env.LUX_TEST_CLI ?? '.venv/bin/lux')
const version = readFileSync('pyproject.toml', 'utf8').match(/^version = "([^"]+)"/m)?.[1]
assert.ok(version, 'Missing project version')
/** Keep registrations inside a disposable home and direct MCP away from the live Hub.
 * @param {import('node:test').TestContext} t
 */
function home(t) {
  // OpenCode does not see plugin changes under a symlinked path, such as macOS /var.
  const dir = realpathSync(mkdtempSync(join(tmpdir(), 'lux-plugins-')))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  /** @type {NodeJS.ProcessEnv} */
  const env = {
    HOME: dir,
    PATH: process.env.PATH,
    OPENCODE_DISABLE_MODELS_FETCH: '1',
    LUX_OPENCODE_URL: 'http://127.0.0.1:1/mcp',
    PUNT_TELEMETRY: 'off',
  }
  /** @param {...string} args */
  const run = (...args) => {
    const result = spawnSync(cli, args, { cwd: dir, env, encoding: 'utf8', timeout: 90000 })
    assert.ifError(result.error)
    assert.equal(result.signal, null)
    return result
  }
  /** @param {...string} args */
  const ok = (...args) => {
    const r = run(...args)
    assert.equal(r.status, 0, r.stdout + r.stderr)
    return r.stdout
  }
  const plugins = join(dir, '.config/opencode/plugins')
  const links = () =>
    existsSync(plugins)
      ? readdirSync(plugins)
          .filter((name) => name.startsWith('punt-lux'))
          .map((name) => join(plugins, name))
      : []
  // Exactly one release may be discoverable at a time.
  const link = () => {
    const [only, ...others] = links()
    assert.ok(only, 'No Lux discovery link')
    assert.deepEqual(others, [])
    return only
  }
  // Releases up to 0.40.0 used this one name for every version.
  return { dir, run, ok, env, links, link, legacy: join(plugins, 'punt-lux') }
}

await test('CLI only, dry run and invalid requests never register a plugin', (t) => {
  const { ok, run, links } = home(t)
  ok('install', '--plugins', 'none')
  const invalid = home(t)
  invalid.env.LUX_NO_PLUGIN = 'yes'
  assert.notEqual(invalid.run('install', '--dry-run').status, 0)
  assert.match(ok('install', '--plugins', 'opencode', '--dry-run'), /opencode/i)
  for (const bad of ['', 'opencode,none', 'pi,pi', 'unknown']) {
    assert.notEqual(run('install', '--plugins', bad).status, 0)
  }
  assert.deepEqual(links(), [])
})

await test('OpenCode and Pi: repeat install and selective removal preserve other settings', (t) => {
  const { dir, ok, links, link } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  mkdirSync(join(dir, '.config/opencode'), { recursive: true })
  const original = '{"plugins":[],"skills":["./another"]}\n'
  writeFileSync(config, original)
  ok('install', '--plugins', 'opencode,pi', '--non-interactive')
  const target = readlinkSync(link())
  /** @type {unknown} */
  const pkg = JSON.parse(readFileSync(join(target, 'package.json'), 'utf8'))
  assert.ok(pkg && typeof pkg === 'object' && 'name' in pkg)
  assert.equal(pkg.name, '@punt-labs/lux-opencode')
  ok('install', '--plugins', 'opencode,pi')
  assert.equal(readlinkSync(link()), target)
  ok('uninstall', '--plugins', 'pi')
  assert.equal(readlinkSync(link()), target)
  ok('uninstall', '--plugins', 'opencode')
  assert.deepEqual(links(), [])
  assert.equal(readFileSync(config, 'utf8'), original)
})

await test('manual MCP configuration is preserved and reported', (t) => {
  const { dir, run, links } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  mkdirSync(join(dir, '.config/opencode'), { recursive: true })
  const original = '{"mcp":{"servers":{"lux":{"type":"remote","url":"http://127.0.0.1:1/mcp"}}}}'
  writeFileSync(config, original)
  const r = run('install', '--plugins', 'opencode')
  assert.notEqual(r.status, 0)
  assert.match(r.stdout + r.stderr, /manual|conflict/i)
  assert.equal(readFileSync(config, 'utf8'), original)
  assert.deepEqual(links(), [])
})

/** Put a host stub first on the child process search path.
 * @param {string} dir @param {NodeJS.ProcessEnv} env @param {string} name @param {string} body
 */
function manager(dir, env, name, body) {
  const file = join(dir, name)
  writeFileSync(file, `#!/bin/sh\nset -eu\n${body}\n`, { mode: 0o755 })
  env.PATH = dir + ':' + env.PATH
}

await test('Devin stays local and Claude uses only the user marketplace', (t) => {
  const { dir, env, ok } = home(t)
  manager(
    dir,
    env,
    'devin',
    `
case "$*" in
  'auth status') echo 'Logged in' ;;
  'plugins list') if [ -f devin-source ]; then echo "lux ${version} $(cat devin-source)"; fi ;;
  'plugins install '*' --local --yes') test -f "$3/.devin-plugin/plugin.json"; test -f "$3/.mcp.json"; echo "$3" > devin-source ;;
  'plugins remove lux --local') rm devin-source ;;
  *) exit 2 ;;
esac`,
  )
  manager(
    dir,
    env,
    'claude',
    `
case "$*" in
  'plugin marketplace list --json') echo '[]' ;;
  'plugin marketplace add https://github.com/punt-labs/claude-plugins.git') : ;;
  'plugin list --json') if [ -f claude-source ]; then echo '[{"id":"lux@punt-labs","scope":"user","enabled":true,"version":"${version}"}]'; else echo '[]'; fi ;;
  'plugin install lux@punt-labs --scope user') touch claude-source ;;
  'plugin uninstall lux@punt-labs --scope user --keep-data') rm claude-source ;;
  *) exit 2 ;;
esac`,
  )
  ok('install', '--plugins', 'claude,devin')
  ok('install', '--plugins', 'claude,devin')
  ok('uninstall', '--plugins', 'devin')
  assert.equal(existsSync(join(dir, 'claude-source')), true)
  assert.equal(existsSync(join(dir, 'devin-source')), false)
  ok('uninstall', '--plugins', 'claude')
  assert.equal(existsSync(join(dir, 'claude-source')), false)
})

await test('failure in a later manager rolls back an earlier registration', (t) => {
  const { dir, env, run, links } = home(t)
  manager(dir, env, 'pi', `case "$1" in list) exit 0 ;; install) touch attempted; exit 1 ;; esac`)
  const result = run('install', '--plugins', 'opencode,pi')
  assert.notEqual(result.status, 0)
  assert.equal(existsSync(join(dir, 'attempted')), true)
  assert.deepEqual(links(), [])
  assert.equal(existsSync(join(dir, '.local/share/punt-labs/lux/registrations/opencode')), false)
})

await test('legacy Claude registrations are verified, disabled plugins fail, managed releases upgrade', (t) => {
  const { dir, env, ok, run } = home(t)
  const receipt = join(dir, '.local/share/punt-labs/lux/registrations/claude')
  manager(
    dir,
    env,
    'claude',
    `case "$*" in
    'plugin list --json') cat state ;;
    'plugin marketplace list --json') cat markets ;;
    'plugin marketplace update punt-labs') touch updated ;;
    'plugin update lux@punt-labs --scope user') cp current state ;;
    *) exit 2 ;;
  esac`,
  )
  /** @param {string} v */
  const entry = (v, enabled = true) =>
    JSON.stringify([{ id: 'lux@punt-labs', scope: 'user', version: v, enabled }])
  mkdirSync(join(dir, '.claude-plugin'))
  writeFileSync(join(dir, 'markets'), JSON.stringify([{ name: 'punt-labs', installLocation: dir }]))
  /** @param {string} v */
  const catalog = (v) =>
    writeFileSync(
      join(dir, '.claude-plugin/marketplace.json'),
      JSON.stringify({ plugins: [{ name: 'lux', version: v }] }),
    )
  catalog(version)
  writeFileSync(join(dir, 'state'), entry(version))
  writeFileSync(join(dir, 'current'), entry(version))
  ok('install', '--plugins', 'claude')
  assert.equal(existsSync(receipt), false)
  writeFileSync(join(dir, 'state'), entry('0.1.0'))
  catalog('0.2.0')
  assert.notEqual(run('install', '--plugins', 'claude').status, 0)
  assert.equal(readFileSync(join(dir, 'state'), 'utf8'), entry('0.1.0'))
  catalog(version)
  ok('install', '--plugins', 'claude')
  assert.equal(readFileSync(join(dir, 'state'), 'utf8'), entry(version))
  assert.equal(existsSync(receipt), false)
  writeFileSync(receipt, 'lux@punt-labs')
  catalog('0.2.0')
  writeFileSync(join(dir, 'state'), entry('0.1.0'))
  assert.notEqual(run('install', '--plugins', 'claude').status, 0)
  assert.equal(readFileSync(join(dir, 'state'), 'utf8'), entry('0.1.0'))
  catalog(version)
  writeFileSync(join(dir, 'state'), entry(version, false))
  assert.notEqual(run('install', '--plugins', 'claude').status, 0)
  writeFileSync(join(dir, 'state'), entry('0.1.0'))
  ok('install', '--plugins', 'claude')
  assert.equal(existsSync(join(dir, 'updated')), true)
})

await test('a failed first Claude install removes only the newly added marketplace', (t) => {
  const { dir, env, run } = home(t)
  manager(
    dir,
    env,
    'claude',
    `case "$*" in
    'plugin list --json'|'plugin marketplace list --json') echo '[]' ;;
    'plugin marketplace add '*) touch market ;;
    'plugin marketplace remove punt-labs') rm market ;;
    'plugin install '*) touch attempted; exit 1 ;;
    *) exit 2 ;;
  esac`,
  )
  assert.notEqual(run('install', '--plugins', 'claude').status, 0)
  assert.equal(existsSync(join(dir, 'attempted')), true)
  assert.equal(existsSync(join(dir, 'market')), false)
})

await test('auto detection skips a signed-out Devin; explicit selection gives a repair', (t) => {
  const { dir, env, run, ok } = home(t)
  manager(dir, env, 'devin', 'exit 1')
  env.PATH = dir
  assert.match(ok('install'), /devin auth login/)
  const result = run('install', '--plugins', 'devin')
  assert.notEqual(result.status, 0)
  assert.match(result.stderr, /devin auth login/)
})

await test('failed OpenCode upgrade restores the previous target and receipt', (t) => {
  const { dir, env, run, link, legacy } = home(t)
  const previous = join(dir, '.local/share/punt-labs/lux-opencode', '0.36.0-' + 'a'.repeat(64))
  const receipts = join(dir, '.local/share/punt-labs/lux/registrations')
  mkdirSync(previous, { recursive: true })
  mkdirSync(receipts, { recursive: true })
  mkdirSync(join(dir, '.config/opencode/plugins'), { recursive: true })
  symlinkSync(previous, legacy)
  writeFileSync(join(receipts, 'opencode'), previous)
  manager(
    dir,
    env,
    'opencode',
    `case "$1 $2" in
    'debug config') echo '[]' ;;
    'plugin list') touch verification; exit 1 ;;
    *) exit 2 ;;
  esac`,
  )
  const r = run('install', '--plugins', 'opencode')
  assert.notEqual(r.status, 0)
  assert.equal(existsSync(join(dir, 'verification')), true)
  assert.equal(readlinkSync(link()), previous)
  assert.equal(readFileSync(join(receipts, 'opencode'), 'utf8'), previous)
})

await test('an OpenCode upgrade keeps one discovery path and leaves user settings alone', (t) => {
  const { dir, ok, link, legacy } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  const receipt = join(dir, '.local/share/punt-labs/lux/registrations/opencode')
  const prior = join(dir, '.local/share/punt-labs/lux-opencode', '0.37.0-' + 'b'.repeat(64))
  mkdirSync(prior, { recursive: true })
  mkdirSync(join(dir, '.config/opencode/plugins'), { recursive: true })
  mkdirSync(join(dir, '.local/share/punt-labs/lux/registrations'), { recursive: true })
  writeFileSync(config, '{"plugins":[],"skills":["./mine"]}\n')
  const original = readFileSync(config)
  symlinkSync(prior, legacy)
  writeFileSync(receipt, prior)
  ok('install', '--plugins', 'opencode', '--non-interactive')
  const current = readlinkSync(link())
  assert.notEqual(current, prior)
  assert.equal(readFileSync(receipt, 'utf8'), current)
  assert.ok(existsSync(join(link(), 'src/index.ts')))
  assert.deepEqual(readFileSync(config), original)
  ok('install', '--plugins', 'opencode')
  assert.equal(readlinkSync(link()), current)
  ok('uninstall', '--plugins', 'opencode')
  assert.equal(existsSync(receipt), false)
  assert.deepEqual(readFileSync(config), original)
})

await test('a running OpenCode server loads an upgrade without a restart', async (t) => {
  const { dir, env, ok, link, legacy } = home(t)
  const store = join(dir, '.local/share/punt-labs')
  const receipt = join(store, 'lux/registrations/opencode')
  ok('install', '--plugins', 'opencode')
  const prior = join(store, 'lux-opencode', '0.37.0-' + 'c'.repeat(64))
  cpSync(readFileSync(receipt, 'utf8'), prior, { recursive: true })
  ok('uninstall', '--plugins', 'opencode')
  symlinkSync(prior, legacy)
  writeFileSync(receipt, prior)
  env.OPENCODE_PASSWORD = 'lux-test'
  const server = spawn('opencode', ['serve', '--port', '0'], {
    cwd: dir,
    env,
    stdio: ['ignore', 'pipe', 'ignore'],
  })
  t.after(async () => {
    if (server.exitCode === null && server.kill()) {
      await once(server, 'exit')
    }
  })
  let output = ''
  server.stdout.setEncoding('utf8').on('data', (/** @type {string} */ part) => (output += part))
  const states = () => {
    const url = output.match(/http:\/\/\S+/)?.[0]
    if (!url) {
      return 'server not listening'
    }
    const directory = 'x-opencode-directory:' + encodeURIComponent(dir)
    const listed = spawnSync('opencode', ['api', 'plugin.list', '--server', url, '-H', directory], {
      cwd: dir,
      env,
      encoding: 'utf8',
      timeout: 20000,
    }).stdout
    // The path proves which release is loaded, not only that one is.
    const found = /"id":\s*"lux"[^]*?"path":\s*"([^"]+)"[^]*?"status":\s*"(\w+)"/.exec(listed)
    return found ? `${found[2]} ${basename(String(found[1]))}` : 'lux not loaded'
  }
  /** @param {string} path @param {string} step */
  const active = async (path, step) => {
    const expected = 'active ' + basename(path)
    const deadline = Date.now() + 20000
    while (states() !== expected && Date.now() < deadline) {
      await delay(500)
    }
    assert.equal(states(), expected, step)
  }
  await active(legacy, 'before the upgrade')
  ok('install', '--plugins', 'opencode')
  assert.notEqual(readFileSync(receipt, 'utf8'), prior)
  await active(link(), 'after the upgrade')
})

await test('a rollback by an older installer does not block a later upgrade or removal', (t) => {
  const { dir, ok, run, links, link, legacy } = home(t)
  const store = join(dir, '.local/share/punt-labs')
  const receipt = join(store, 'lux/registrations/opencode')
  ok('install', '--plugins', 'opencode')
  const current = readFileSync(receipt, 'utf8')
  const prior = join(store, 'lux-opencode', '0.40.0-' + 'd'.repeat(64))
  mkdirSync(prior)
  // 0.40.0 knows only this name and leaves the newer link in place.
  const rollback = () => {
    symlinkSync(prior, legacy)
    writeFileSync(receipt, prior)
  }
  rollback()
  assert.equal(links().length, 2)
  ok('install', '--plugins', 'opencode')
  assert.equal(readlinkSync(link()), current)
  rollback()
  ok('uninstall', '--plugins', 'opencode')
  assert.deepEqual(links(), [])
  ok('install', '--plugins', 'opencode')
  const foreign = join(dirname(legacy), 'punt-lux-0.1.0-' + 'e'.repeat(64))
  symlinkSync(dir, foreign)
  const refused = run('uninstall', '--plugins', 'opencode')
  assert.notEqual(refused.status, 0)
  assert.match(refused.stderr, /preserve an unmanaged plugin at punt-lux-0\.1\.0/)
  assert.equal(readlinkSync(foreign), dir)
})

await test('preserve unrelated plugin registrations and refuse tampered caches', (t) => {
  const { dir, run, ok, link } = home(t)
  const other = join(dir, '.config/opencode/plugins/punt-biff')
  mkdirSync(other, { recursive: true })
  writeFileSync(join(other, 'README'), 'unrelated')
  ok('install', '--plugins', 'opencode')
  writeFileSync(join(readlinkSync(link()), 'src/index.ts'), 'modified')
  const result = run('install', '--plugins', 'opencode')
  assert.notEqual(result.status, 0)
  assert.match(result.stderr, /Modified Lux plugin file/)
  assert.equal(readFileSync(join(other, 'README'), 'utf8'), 'unrelated')
})

await test('automatic removal retires an owned link even when other hosts are unavailable', (t) => {
  const { dir, env, ok, links } = home(t)
  ok('install', '--plugins', 'opencode')
  const receipts = join(dir, '.local/share/punt-labs/lux/registrations')
  writeFileSync(join(receipts, 'devin'), 'retained')
  manager(dir, env, 'devin', 'exit 1')
  env.PATH = dir
  assert.match(ok('uninstall'), /devin auth login/)
  assert.deepEqual(links(), [])
  assert.equal(readFileSync(join(receipts, 'devin'), 'utf8'), 'retained')
})
