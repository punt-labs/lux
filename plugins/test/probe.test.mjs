import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import test from 'node:test'

/** Exercise the wheel's standalone probe without a running host or Hub.
 * @param {string} input
 */
function probe(input) {
  /** @type {unknown} */
  const pkg = JSON.parse(readFileSync('plugins/opencode/package.json', 'utf8'))
  assert.ok(pkg && typeof pkg === 'object' && 'version' in pkg && typeof pkg.version === 'string')
  const version = pkg.version
  const result = spawnSync(
    process.execPath,
    [
      '--import',
      './plugins/test/probe-fetch.mjs',
      'src/punt_lux/service/opencode_probe.mjs',
      version,
    ],
    {
      input,
      encoding: 'utf8',
      timeout: 5000,
      env: { LUX_OPENCODE_URL: 'http://127.0.0.1:1/mcp' },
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

await test('doctor reads the packaged catalog and reports failed diagnostic session cleanup', () => {
  const skills = JSON.stringify(
    Array.from({ length: 12 }, (_, i) => ({ name: i ? `lux/${i}` : 'lux/elements' })),
  )
  const output = probe(
    JSON.stringify({
      version: '2.6.4',
      'config.get': '[]',
      'skill.list': skills,
      'command.list': skills,
      'plugin.list': JSON.stringify([
        {
          id: 'lux',
          source: { path: 'plugins/opencode' },
          state: { status: 'active' },
          features: { server: true, rpc: true, tui: true },
        },
      ]),
      'mcp.list': JSON.stringify([{ name: 'lux', status: { status: 'connected' } }]),
    }),
  )
  assert.match(output, /^ok 28 packaged native commands$/m)
  assert.match(output, /^ok 12 OpenCode skills and slash commands$/m)
  assert.match(output, /^fail 30 Hub tools:/m)
  assert.match(output, /^ok Display response$/m)
  assert.match(output, /^info Could not confirm cleanup/m)
})
