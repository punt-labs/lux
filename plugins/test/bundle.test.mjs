import assert from 'node:assert/strict'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'

await test('release builder rejects a mismatched version before writing a bundle', () => {
  assert.throws(
    () =>
      execFileSync('.venv/bin/python', ['tools/opencode_release.py', '999.0.0'], { stdio: 'pipe' }),
    /version mismatch/,
  )
  const version = readFileSync('pyproject.toml', 'utf8').match(/^version = "([^"]+)"/m)?.[1]
  assert.ok(version, 'Missing project version')
  execFileSync('.venv/bin/python', ['tools/opencode_release.py', version])
  /** @type {unknown} */
  const manifest = JSON.parse(readFileSync('src/punt_lux/installation/bundles.json', 'utf8'))
  assert.ok(manifest && typeof manifest === 'object' && 'version' in manifest)
  assert.ok('opencode' in manifest && 'pi' in manifest && 'devin' in manifest)
  for (const digest of [manifest.opencode, manifest.pi, manifest.devin]) {
    assert.ok(typeof digest === 'string')
    assert.match(digest, /^[0-9a-f]{64}$/)
  }
  assert.equal(manifest.version, version)
})

await test('Pi and Devin package the same skill and only their own host metadata', (t) => {
  const root = mkdtempSync(join(tmpdir(), 'lux-bundle-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const version = readFileSync('pyproject.toml', 'utf8').match(/^version = "([^"]+)"/m)?.[1]
  assert.ok(version)
  for (const host of ['pi', 'devin']) {
    const dir = join(root, host)
    execFileSync('.venv/bin/python', [
      '-m',
      'zipfile',
      '-e',
      `src/punt_lux/installation/${host}.zip`,
      dir,
    ])
    const path = host === 'pi' ? 'package.json' : '.devin-plugin/plugin.json'
    const meta =
      host === 'pi'
        ? {
            name: '@punt-labs/lux-pi',
            type: 'module',
            pi: { skills: ['./skills'], extensions: ['./pi/index.ts'] },
          }
        : { name: 'lux', description: 'Lux visual tools for Devin' }
    if (host === 'pi') {
      for (const file of [
        'index',
        'capture',
        'session',
        'connection',
        'preference',
        'scenes',
        'topics',
        'wake',
      ]) {
        const entry = `pi/${file}.ts`
        assert.deepEqual(readFileSync(join(dir, entry)), readFileSync(join('plugins', entry)))
      }
      assert.ok(readFileSync(join(dir, 'opencode/src/hub.ts')).length)
      assert.ok(readFileSync(join(dir, 'node_modules/ws/package.json')).length)
    } else {
      assert.deepEqual(JSON.parse(readFileSync('plugins/devin/plugin.json', 'utf8')), meta)
    }
    assert.deepEqual(JSON.parse(readFileSync(join(dir, path), 'utf8')), { ...meta, version })
    const skill = 'skills/lux/SKILL.md'
    assert.deepEqual(readFileSync(join(dir, skill)), readFileSync(join('plugins/shared', skill)))
    assert.deepEqual(readFileSync(join(dir, 'LICENSE')), readFileSync('LICENSE'))
    const expected = [path, skill, 'LICENSE']
    if (host === 'pi') {
      expected.push(
        'pi/index.ts',
        'pi/capture.ts',
        'pi/connection.ts',
        'pi/session.ts',
        'pi/preference.ts',
        'pi/scenes.ts',
        'pi/topics.ts',
        'pi/wake.ts',
      )
    }
    if (host === 'devin') {
      expected.push('.mcp.json')
      assert.deepEqual(readFileSync(join(dir, '.mcp.json')), readFileSync('plugins/devin/mcp.json'))
    }
    const files = readdirSync(dir, { recursive: true, withFileTypes: true })
      .filter((entry) => entry.isFile())
      .map((entry) => join(entry.parentPath, entry.name).slice(dir.length + 1))
    if (host === 'pi') {
      /** @type {unknown} */
      const catalog = JSON.parse(readFileSync('plugins/catalog.json', 'utf8'))
      assert.ok(catalog && typeof catalog === 'object' && 'harnesses' in catalog)
      const { harnesses } = catalog
      assert.ok(harnesses && typeof harnesses === 'object' && 'pi' in harnesses)
      const { pi } = harnesses
      assert.ok(pi && typeof pi === 'object' && 'inputs' in pi && Array.isArray(pi.inputs))
      const inputs = new Set(/** @type {unknown[]} */ (pi.inputs))
      for (const file of files.filter((name) => /^(pi|opencode)\//.test(name))) {
        assert.ok(inputs.has(`plugins/${file}`), `Missing Pi input: ${file}`)
      }
    }
    const top = files.filter((file) => host !== 'pi' || !/^(node_modules|opencode)\//.test(file))
    assert.deepEqual(top.sort(), expected.sort())
  }
})

await test('the wheel leaves compiler tools and the renderer to their owners', () => {
  const archive = 'src/punt_lux/installation/opencode.zip'
  const names = execFileSync(
    '.venv/bin/python',
    [
      '-c',
      'import sys, zipfile; print(*zipfile.ZipFile(sys.argv[1]).namelist(), sep="\\n")',
      archive,
    ],
    { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 },
  ).split('\n')
  for (const name of [
    'typescript',
    'eslint',
    'prettier',
    'c8',
    '@opentui/core',
    '@opentui/solid',
    '@opencode/theme',
  ]) {
    assert.ok(
      !names.some((path) => path.endsWith(`node_modules/${name}/package.json`)),
      `Unexpected bundled dependency: ${name}`,
    )
  }
  for (const name of [
    '@opencode/plugin',
    '@modelcontextprotocol/sdk',
    'zod',
    'ws',
    'string-width',
  ]) {
    assert.ok(
      names.includes(`node_modules/${name}/package.json`),
      `Missing runtime dependency: ${name}`,
    )
  }
})
