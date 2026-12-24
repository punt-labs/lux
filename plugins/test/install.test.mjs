import test from 'node:test'
import assert from 'node:assert/strict'
import {
  mkdtempSync,
  readFileSync,
  writeFileSync,
  mkdirSync,
  existsSync,
  readlinkSync,
  rmSync,
  symlinkSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { resolve, join } from 'node:path'
import { spawnSync } from 'node:child_process'

const cli = resolve(process.env.LUX_TEST_CLI ?? '.venv/bin/lux')
const version = readFileSync('pyproject.toml', 'utf8').match(/^version = "([^"]+)"/m)?.[1]
assert.ok(version, 'Missing project version')
/** Keep registrations inside a disposable home and direct MCP away from the live Hub.
 * @param {import('node:test').TestContext} t
 */
function home(t) {
  const dir = mkdtempSync(join(tmpdir(), 'lux-plugins-'))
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
  return { dir, run, ok, env, link: join(dir, '.config/opencode/plugins/punt-lux') }
}

await test('CLI only, dry run and invalid requests never register a plugin', (t) => {
  const { ok, run, link } = home(t)
  ok('install', '--plugins', 'none')
  const invalid = home(t)
  invalid.env.LUX_NO_PLUGIN = 'yes'
  assert.notEqual(invalid.run('install', '--dry-run').status, 0)
  assert.match(ok('install', '--plugins', 'opencode', '--dry-run'), /opencode/i)
  for (const bad of ['', 'opencode,none', 'pi,pi', 'unknown']) {
    assert.notEqual(run('install', '--plugins', bad).status, 0)
  }
  assert.equal(existsSync(link), false)
})

await test('OpenCode and Pi: repeat install and selective removal preserve other settings', (t) => {
  const { dir, link, ok } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  mkdirSync(join(dir, '.config/opencode'), { recursive: true })
  const original = '{"plugins":[],"skills":["./another"]}\n'
  writeFileSync(config, original)
  ok('install', '--plugins', 'opencode,pi', '--non-interactive')
  const target = readlinkSync(link)
  /** @type {unknown} */
  const pkg = JSON.parse(readFileSync(join(target, 'package.json'), 'utf8'))
  assert.ok(pkg && typeof pkg === 'object' && 'name' in pkg)
  assert.equal(pkg.name, '@punt-labs/lux-opencode')
  ok('install', '--plugins', 'opencode,pi')
  assert.equal(readlinkSync(link), target)
  ok('uninstall', '--plugins', 'pi')
  assert.equal(readlinkSync(link), target)
  ok('uninstall', '--plugins', 'opencode')
  assert.equal(existsSync(link), false)
  assert.equal(readFileSync(config, 'utf8'), original)
})

await test('manual MCP configuration is preserved and reported', (t) => {
  const { dir, run, link } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  mkdirSync(join(dir, '.config/opencode'), { recursive: true })
  const original = '{"mcp":{"servers":{"lux":{"type":"remote","url":"http://127.0.0.1:1/mcp"}}}}'
  writeFileSync(config, original)
  const r = run('install', '--plugins', 'opencode')
  assert.notEqual(r.status, 0)
  assert.match(r.stdout + r.stderr, /manual|conflict/i)
  assert.equal(readFileSync(config, 'utf8'), original)
  assert.equal(existsSync(link), false)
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
  const { dir, env, link, run } = home(t)
  manager(dir, env, 'pi', `case "$1" in list) exit 0 ;; install) touch attempted; exit 1 ;; esac`)
  const result = run('install', '--plugins', 'opencode,pi')
  assert.notEqual(result.status, 0)
  assert.equal(existsSync(join(dir, 'attempted')), true)
  assert.equal(existsSync(link), false)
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
  const { dir, env, link, run } = home(t)
  const previous = join(dir, '.local/share/punt-labs/lux-opencode', '0.36.0-' + 'a'.repeat(64))
  const receipts = join(dir, '.local/share/punt-labs/lux/registrations')
  mkdirSync(previous, { recursive: true })
  mkdirSync(receipts, { recursive: true })
  mkdirSync(join(dir, '.config/opencode/plugins'), { recursive: true })
  symlinkSync(previous, link)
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
  assert.equal(readlinkSync(link), previous)
  assert.equal(readFileSync(join(receipts, 'opencode'), 'utf8'), previous)
})

await test('an OpenCode upgrade keeps one discovery path and leaves user settings alone', (t) => {
  const { dir, link, ok } = home(t)
  const config = join(dir, '.config/opencode/opencode.json')
  const receipt = join(dir, '.local/share/punt-labs/lux/registrations/opencode')
  const prior = join(dir, '.local/share/punt-labs/lux-opencode', '0.37.0-' + 'b'.repeat(64))
  mkdirSync(prior, { recursive: true })
  mkdirSync(join(dir, '.config/opencode/plugins'), { recursive: true })
  mkdirSync(join(dir, '.local/share/punt-labs/lux/registrations'), { recursive: true })
  writeFileSync(config, '{"plugins":[],"skills":["./mine"]}\n')
  const original = readFileSync(config)
  symlinkSync(prior, link)
  writeFileSync(receipt, prior)
  ok('install', '--plugins', 'opencode', '--non-interactive')
  const current = readlinkSync(link)
  assert.notEqual(current, prior)
  assert.equal(readFileSync(receipt, 'utf8'), current)
  assert.ok(existsSync(join(link, 'src/index.ts')))
  assert.deepEqual(readFileSync(config), original)
  ok('install', '--plugins', 'opencode')
  assert.equal(readlinkSync(link), current)
  ok('uninstall', '--plugins', 'opencode')
  assert.equal(existsSync(receipt), false)
  assert.deepEqual(readFileSync(config), original)
})

await test('preserve unrelated plugin registrations and refuse tampered caches', (t) => {
  const { dir, link, run, ok } = home(t)
  const other = join(dir, '.config/opencode/plugins/punt-biff')
  mkdirSync(other, { recursive: true })
  writeFileSync(join(other, 'README'), 'unrelated')
  ok('install', '--plugins', 'opencode')
  writeFileSync(join(readlinkSync(link), 'src/index.ts'), 'modified')
  const result = run('install', '--plugins', 'opencode')
  assert.notEqual(result.status, 0)
  assert.match(result.stderr, /Modified Lux plugin file/)
  assert.equal(readFileSync(join(other, 'README'), 'utf8'), 'unrelated')
})

await test('automatic removal retires an owned link even when other hosts are unavailable', (t) => {
  const { dir, env, link, ok } = home(t)
  ok('install', '--plugins', 'opencode')
  const receipts = join(dir, '.local/share/punt-labs/lux/registrations')
  writeFileSync(join(receipts, 'devin'), 'retained')
  manager(dir, env, 'devin', 'exit 1')
  env.PATH = dir
  assert.match(ok('uninstall'), /devin auth login/)
  assert.equal(existsSync(link), false)
  assert.equal(readFileSync(join(receipts, 'devin'), 'utf8'), 'retained')
})
