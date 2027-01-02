import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import {
  copyFileSync,
  readFileSync,
  mkdtempSync,
  mkdirSync,
  readdirSync,
  rmSync,
  writeFileSync,
  symlinkSync,
  unlinkSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, join, resolve } from 'node:path'
import test from 'node:test'

const packaged = readdirSync('plugin/skills').map((name) => `lux/${name}`)

/** Exercise the wheel's standalone probe without a running host or Hub.
 * @param {string} input
 * @param {string} [home]
 * @param {string} [script]
 * @param {string} [pingFault] Make the fake Hub answer ping with this error.
 */
function probe(input, home, script = 'src/punt_lux/service/opencode_probe.mjs', pingFault = '') {
  /** @type {unknown} */
  const pkg = JSON.parse(readFileSync('plugins/opencode/package.json', 'utf8'))
  assert.ok(pkg && typeof pkg === 'object' && 'version' in pkg && typeof pkg.version === 'string')
  const version = pkg.version
  const result = spawnSync(
    process.execPath,
    ['--import', './plugins/test/probe-fetch.mjs', script, version],
    {
      input,
      encoding: 'utf8',
      timeout: 5000,
      env: {
        HOME: home ?? '/nonexistent',
        LUX_OPENCODE_URL: 'http://127.0.0.1:1/mcp',
        ...(pingFault && { LUX_TEST_PING_FAULT: pingFault }),
      },
    },
  )
  assert.ifError(result.error)
  assert.equal(result.stderr, '')
  assert.equal(result.status, 0)
  assert.doesNotMatch(result.stdout, /private-token/)
  return result.stdout
}

await test('doctor reports damaged registry input without exposing the payload', () => {
  for (const input of [
    'private-token',
    JSON.stringify({ version: '2.6.4', 'config.get': '["private-token"]' }),
  ]) {
    const output = probe(input)
    assert.match(output, /^fail OpenCode registry:/m)
    assert.doesNotMatch(output, /ok OpenCode configuration/)
  }
})

await test('doctor directs missing OpenCode installations to the product installer', () => {
  const output = probe(
    JSON.stringify({ version: '2.6.4', 'config.get': '[]', 'plugin.list': '[]' }),
  )
  assert.match(output, /fail OpenCode registration: .*sh install\.sh --plugins opencode/)
})

await test('doctor recognizes tested OpenCode patches and only notes untested versions', () => {
  for (const version of ['opencode v2.6.6', '2.6.4', '2.6.7', 'opencode v2.5.1']) {
    const output = probe(JSON.stringify({ version, 'config.get': '[]', 'plugin.list': '[]' }))
    const tested = version.endsWith('2.6.6') || version === '2.6.4'
    assert.match(
      output,
      tested ? /^ok OpenCode compatibility$/m : /^info OpenCode compatibility: /m,
    )
    assert.doesNotMatch(output, /fail OpenCode compatibility/)
  }
})

await test('doctor notes a closed Display without failing the installation', () => {
  for (const fault of ['not running', 'Error executing tool ping: not running']) {
    const output = probe(inventory('plugins/opencode'), undefined, undefined, fault)
    assert.match(output, /^info Display response: /m)
    assert.doesNotMatch(output, /^(?:ok|fail) Display response/m)
  }
})

await test('doctor fails a Display that is running but does not answer properly', () => {
  for (const fault of ['timeout', 'error: bad frame']) {
    const output = probe(inventory('plugins/opencode'), undefined, undefined, fault)
    assert.match(output, /^fail Display response: /m)
    assert.doesNotMatch(output, /^(?:ok|info) Display response/m)
  }
})

await test('doctor checks the registry location before trusting manual MCP settings', () => {
  const data = [{ info: { mcp: { servers: { lux: { type: 'local', token: 'private-token' } } } } }]
  /** @param {string} directory */
  const registry = (directory) =>
    JSON.stringify({
      version: '2.6.4',
      'config.get': JSON.stringify({ location: { directory }, data }),
    })
  assert.match(probe(registry('/private-token')), /fail OpenCode registry:/)
  assert.match(
    probe(registry(process.cwd())),
    /fail OpenCode configuration: remove the manual Lux MCP entry/,
  )
})

/** @param {string} path */
function inventory(path, manual = false, names = packaged) {
  const skills = JSON.stringify(names.map((name) => ({ name })))
  return JSON.stringify({
    version: '2.6.4',
    'config.get': JSON.stringify(manual ? [{ info: { plugins: [path] } }] : []),
    'skill.list': skills,
    'command.list': skills,
    'plugin.list': JSON.stringify([
      {
        id: 'lux',
        source: { path },
        state: { status: 'active' },
        features: { server: true, rpc: true, tui: true },
      },
    ]),
    'mcp.list': JSON.stringify([{ name: 'lux', status: { status: 'connected' } }]),
  })
}

await test('doctor distinguishes a matching pin, managed installation and stale receipt', (t) => {
  const home = mkdtempSync(join(tmpdir(), 'lux-wheel-'))
  t.after(() => rmSync(home, { recursive: true, force: true }))
  const store = join(home, '.local/share/punt-labs')
  const digest = 'a'.repeat(64)
  /** @type {unknown} */
  const pkg = JSON.parse(readFileSync('plugins/opencode/package.json', 'utf8'))
  assert.ok(pkg && typeof pkg === 'object' && 'version' in pkg && typeof pkg.version === 'string')
  const version = pkg.version
  const target = join(store, 'lux-opencode', `${version}-${digest}`)
  const registrations = join(store, 'lux/registrations')
  const config = join(home, '.config/opencode/plugins')
  for (const dir of [
    target,
    registrations,
    config,
    join(home, 'service'),
    join(home, 'installation'),
  ]) {
    mkdirSync(dir, { recursive: true })
  }
  const script = join(home, 'service/opencode_probe.mjs')
  copyFileSync('src/punt_lux/service/opencode_probe.mjs', script)
  writeFileSync(join(home, 'installation/bundles.json'), JSON.stringify({ opencode: digest }))
  copyFileSync('plugins/opencode/package.json', join(target, 'package.json'))
  symlinkSync(resolve('plugins/opencode/src'), join(target, 'src'), 'dir')
  assert.match(probe(inventory(target), home, script), /manual version pin.*ok Display response/s)
  const link = join(config, 'punt-lux')
  symlinkSync(target, link, 'dir')
  const receipt = join(registrations, 'opencode')
  writeFileSync(receipt, target)
  assert.match(
    probe(inventory(link), home, script),
    /managed plugins\/punt-lux.*ok Display response/s,
  )
  // Each release now has its own link name.
  const named = join(config, 'punt-lux-' + basename(target))
  unlinkSync(link)
  symlinkSync(target, named, 'dir')
  assert.match(
    probe(inventory(named), home, script),
    /managed plugins\/punt-lux.*ok Display response/s,
  )
  writeFileSync(receipt, join(store, 'private-token'))
  assert.match(
    probe(inventory(target, true), home, script),
    /manual version pin.*ok Display response/s,
  )
  assert.match(probe(inventory(link), home, script), /fail OpenCode installation source:/)
  assert.match(probe(inventory(named), home, script), /fail OpenCode installation source:/)
})

await test('doctor reports registration drift without printing paths or reading input', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'lux-doctor-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const registration = join(dir, '.local/share/punt-labs/lux/registrations')
  mkdirSync(registration, { recursive: true })
  const link = join(dir, '.config/opencode/plugins/punt-lux')
  mkdirSync(join(dir, '.config/opencode/plugins'), { recursive: true })
  symlinkSync(resolve('plugins/opencode'), link, 'dir')
  writeFileSync(join(registration, 'opencode'), join(dir, 'private-token'))
  const result = probe(inventory(link), dir)
  assert.match(result, /fail OpenCode installation source:/)
  assert.doesNotMatch(result, /ok Display response/)
  const manual = probe(inventory(resolve('plugins/opencode'), true), dir)
  assert.match(manual, /info OpenCode source: manual/)
  assert.match(manual, /ok Display response/)
  // A name like a managed link, but not one the installer makes.
  const own = join(dir, '.config/opencode/plugins/punt-lux-dev')
  symlinkSync(resolve('plugins/opencode'), own, 'dir')
  rmSync(join(registration, 'opencode'))
  assert.match(probe(inventory(own), dir), /info OpenCode source: manual/)
})

await test('doctor reads the packaged catalog and reports failed diagnostic session cleanup', () => {
  const output = probe(inventory('plugins/opencode'))
  assert.match(output, /info OpenCode source: manual/)
  assert.match(output, /^ok 28 packaged native commands$/m)
  assert.match(output, skillsLine('ok', packaged.length))
  assert.match(output, /^fail 30 Hub tools:/m)
  assert.match(output, /^ok Display response$/m)
  assert.match(output, /^info Could not confirm cleanup/m)
})

/** @param {'ok' | 'fail'} status @param {number} count */
function skillsLine(status, count) {
  return RegExp(`^${status} ${count} OpenCode skills and slash commands(?::|$)`, 'm')
}

await test('doctor requires exactly the skills the installed package carries', () => {
  const count = packaged.length
  assert.match(probe(inventory('plugins/opencode')), skillsLine('ok', count))
  const [first = '', ...rest] = packaged
  for (const names of [
    packaged.slice(1),
    [...packaged, first],
    [...rest, rest[0] ?? ''],
    [...rest, 'lux/stray'],
    [...packaged, 'lux/stray'],
  ]) {
    const output = probe(inventory('plugins/opencode', false, names))
    assert.match(output, skillsLine('fail', count))
    assert.match(output, /^ok Display response$/m)
  }
})

await test('doctor fails the skill check when the packaged skill list is unusable', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'lux-skills-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  mkdirSync(join(dir, 'src'))
  for (const file of ['package.json', 'src/commands.generated.ts']) {
    copyFileSync(join('plugins/opencode', file), join(dir, file))
  }
  const source = join(dir, 'src/skills.generated.ts')
  for (const content of [
    undefined,
    'private-token',
    'export const skills = [private-token]\n',
    'export const skills = []\n',
    'export const skills = [{"name": 1}]\n',
  ]) {
    if (content !== undefined) {
      writeFileSync(source, content)
    }
    const output = probe(inventory(dir, false, []))
    assert.match(output, /^fail OpenCode skills and slash commands: /m)
    assert.doesNotMatch(output, /OpenCode registry/)
    assert.match(output, /^ok Display response$/m)
  }
})
