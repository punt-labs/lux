import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'

const script = fileURLToPath(new URL('../../install.sh', import.meta.url))
await test('README links to supported harness setup and keeps developer builds separate', () => {
  const readme = readFileSync(new URL('../../README.md', import.meta.url), 'utf8')
  const setup = readFileSync(new URL('../../docs/setup-one-host.md', import.meta.url), 'utf8')
  for (const [name, section] of [
    ['Claude Code', 'claude-code'],
    ['OpenCode', 'opencode'],
    ['Pi', 'pi'],
  ]) {
    assert.ok(
      readme.includes(`[${name}](docs/setup-one-host.md#${section})`),
      `Missing ${name} setup link`,
    )
    assert.ok(setup.split('\n').includes(`### ${name}`), `Missing ${name} guidance`)
  }
  assert.doesNotMatch(readme, /uv build|uv tool install|make install|brew install/)
  for (const guide of [readme, setup]) {
    for (const block of guide.matchAll(/```(?:bash|sh)\n([\s\S]*?)\n```/g)) {
      assert.equal(block[1]?.split('\n').length, 1)
    }
  }
})
await test('user guides and diagnostics use the same OpenCode installer command', () => {
  for (const path of [
    'docs/setup-one-host.md',
    'plugins/opencode/README.md',
    'docs/opencode-doctor.md',
  ]) {
    const guide = readFileSync(new URL('../../' + path, import.meta.url), 'utf8')
    assert.match(guide, /sh install\.sh --plugins opencode\b/, path)
    assert.doesNotMatch(guide, /\b(?:make install-opencode|lux install --plugins)\b/, path)
  }
})
/** Run only with a synthetic PATH. A timeout must never count as an expected rejection.
 * @param {string[]} args @param {NodeJS.ProcessEnv} env
 */
function shell(args, env) {
  const result = spawnSync('/bin/sh', [script, ...args], { env, encoding: 'utf8', timeout: 5000 })
  assert.ifError(result.error)
  assert.equal(result.signal, null)
  return result
}
/** @param {string[]} args @param {NodeJS.ProcessEnv} [env] */
const run = (args, env = {}) => shell(['--dry-run', ...args], { PATH: '/nonexistent', ...env })

await test('bootstrap can preview any host or a CLI-only install before installing prerequisites', () => {
  for (const selection of ['none', 'pi', 'opencode', 'claude,pi,opencode,devin']) {
    const r = run(['--plugins', selection, '--non-interactive'], { LUX_PLUGINS: 'claude' })
    assert.equal(r.status, 0, r.stdout + r.stderr)
    assert.ok(r.stdout.includes(`plugins: ${selection}`))
  }
  assert.match(run(['--no-plugin']).stdout, /plugins: none/)
  assert.match(run([], { LUX_PLUGINS: 'opencode' }).stdout, /plugins: opencode/)
})

await test('invalid or conflicting selections fail before side effects', () => {
  for (const value of ['', 'pi,pi', 'none,opencode', 'claude,', 'unknown', 'pi,,devin']) {
    assert.equal(run(['--plugins', value]).status, 2)
  }
  assert.equal(run(['--no-plugin', '--plugins=pi']).status, 2)
  assert.equal(run([], { LUX_NO_PLUGIN: 'yes' }).status, 2)
})

/** Give each installer a disposable home containing only stub executables.
 * @param {import('node:test').TestContext} t
 */
function bootstrap(t) {
  const dir = mkdtempSync(join(tmpdir(), 'lux-bootstrap-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  /** @param {string} name @param {string} body */
  const stub = (name, body) =>
    writeFileSync(join(dir, name), '#!/bin/sh\n' + body + '\n', { mode: 0o755 })
  stub('uv', 'if [ "$1 $2" = "tool dir" ]; then echo "$HOME"; fi')
  stub('pgrep', 'exit 1')
  stub('python3', 'echo 13')
  /** @param {...string} args */
  const invoke = (...args) => shell(args, { HOME: dir, PATH: dir })
  return { dir, stub, invoke }
}

await test('developer upgrades refresh a managed OpenCode registration without opting new users in', (t) => {
  const { dir, stub } = bootstrap(t)
  const receipt = join(dir, '.local/share/punt-labs/lux/registrations')
  mkdirSync(receipt, { recursive: true })
  stub('lux', 'echo "$@" >> "$HOME/calls"')
  stub('opencode', 'exit 0')
  stub('ls', 'echo fixture.whl')
  const calls = join(dir, 'calls')
  const make = (target = 'install', overrides = {}, failure = '') => {
    writeFileSync(calls, '')
    const result = spawnSync(
      '/usr/bin/make',
      ['-o', 'build', '-f', fileURLToPath(new URL('../../Makefile', import.meta.url)), target],
      { cwd: dir, env: { HOME: dir, PATH: dir, ...overrides }, encoding: 'utf8', timeout: 10000 },
    )
    assert.ifError(result.error)
    if (failure) {
      assert.equal(result.status, 2)
      assert.ok(result.stderr.includes(failure), result.stderr)
    } else {
      assert.equal(result.status, 0, result.stdout + result.stderr)
      if (Object.keys(overrides).length) {
        assert.match(result.stderr, /make install-opencode/)
      }
    }
    return readFileSync(calls, 'utf8')
  }
  assert.equal(make(), '')
  assert.equal(make('install-opencode'), 'install --plugins opencode --non-interactive\n')
  writeFileSync(join(receipt, 'opencode'), 'previous')
  assert.equal(make('install', { UV_TOOL_DIR: join(dir, 'sandbox') }), '')
  assert.equal(make('install', { UV_TOOL_BIN_DIR: join(dir, 'sandbox-bin') }), '')
  assert.equal(make(), 'install --plugins opencode --non-interactive\n')
  assert.equal(make('install-opencode'), 'install --plugins opencode --non-interactive\n')
  stub('lux', 'exit 1')
  make('install', {}, 'wheel installed')
  rmSync(join(dir, 'opencode'))
  stub('uv', 'echo invoked >> "$HOME/calls"')
  assert.equal(make('install', {}, 'OpenCode must be on PATH'), '')
})

await test('a forwarded Display permits a Hub upgrade without touching the Display service', (t) => {
  const { dir, stub, invoke } = bootstrap(t)
  stub('lux', 'echo "$@" >> "$HOME/calls"\necho --plugins')
  for (const cmd of ['pgrep', 'curl', 'opencode']) {
    stub(cmd, 'exit 0')
  }
  const args = ['--plugins', 'opencode', '--no-display']
  const preview = invoke(...args, '--dry-run')
  assert.equal(preview.status, 0, preview.stderr)
  assert.match(preview.stdout, /skip local Display/)
  const result = invoke(...args)
  assert.equal(result.status, 0, result.stderr)
  const calls = readFileSync(join(dir, 'calls'), 'utf8')
  assert.match(calls, /hub install\nhub restart/)
  assert.doesNotMatch(calls, /display (install|restart)/)
  assert.match(calls, /install --plugins opencode --non-interactive/)
  assert.match(calls, /doctor --host opencode/)
})

await test('old wheel keeps automatic Claude setup but rejects explicit unsupported hosts', (t) => {
  const { dir, stub, invoke } = bootstrap(t)
  stub('lux', 'echo "$@" >> "$HOME/calls"')
  for (const cmd of ['curl', 'opencode', 'claude', 'pi', 'grep']) {
    stub(cmd, 'exit 0')
  }
  const auto = invoke()
  assert.equal(auto.status, 0, auto.stdout + auto.stderr)
  assert.match(readFileSync(join(dir, 'calls'), 'utf8'), /^install$/m)
  assert.notEqual(invoke('--plugins', 'opencode').status, 0)
})

await test('bootstrap forwards selection to the wheel and leaves CLI-only hosts headless', (t) => {
  const { dir, stub, invoke } = bootstrap(t)
  stub('lux', 'echo "$@" >> "$HOME/calls"\necho --plugins')
  for (const cmd of ['curl', 'opencode', 'git']) {
    stub(cmd, 'exit 0')
  }
  for (const host of ['none', 'opencode']) {
    writeFileSync(join(dir, 'calls'), '')
    const r = invoke('--plugins', host)
    assert.equal(r.status, 0, r.stderr + r.stdout)
    const calls = readFileSync(join(dir, 'calls'), 'utf8')
    assert.match(calls, new RegExp(`install --plugins ${host}`))
    assert.match(calls, new RegExp(`doctor --host ${host}`))
    assert.equal(calls.includes('display install'), host !== 'none')
  }
})

await test('an upgrade restarts the window once on a Mac and always refreshes the service', (t) => {
  /** @param {string} system @param {string} lux */
  const displayCalls = (system, lux = '') => {
    const { dir, stub, invoke } = bootstrap(t)
    stub('lux', `echo "$@" >> "$HOME/calls"\necho --plugins\n${lux}`)
    stub('uname', `echo ${system}`)
    for (const cmd of ['pgrep', 'curl', 'opencode']) {
      stub(cmd, 'exit 0')
    }
    const result = invoke('--plugins', 'opencode')
    assert.equal(result.status, 0, result.stdout + result.stderr)
    assert.doesNotMatch(result.stdout + result.stderr, /Display was not restarted/)
    const calls = readFileSync(join(dir, 'calls'), 'utf8').split('\n')
    return calls.filter((call) => call.startsWith('display '))
  }
  // On macOS restart refreshes the service itself; elsewhere only install does.
  assert.deepEqual(displayCalls('Darwin'), ['display restart'])
  assert.deepEqual(displayCalls('Linux'), ['display install', 'display restart'])
  // A Display that was never registered cannot be restarted until it is.
  const unregistered = `case "$*" in
    'display install') : > "$HOME/registered" ;;
    'display restart') [ -f "$HOME/registered" ] || exit 1 ;;
  esac`
  assert.deepEqual(displayCalls('Darwin', unregistered), [
    'display restart',
    'display install',
    'display restart',
  ])
})
