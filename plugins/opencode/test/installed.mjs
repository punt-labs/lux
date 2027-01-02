import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { z } from 'zod'
import { listing, packed, roster } from './probe-data.mjs'
import { withControl } from './host/control.mjs'
import { afterShow, inspectScene, rectangle } from './host/inspection.mjs'
import { withClaude } from './host/claude.mjs'
import { withHost } from './host/open-code.mjs'
import { visualSkills } from './host/visual-skills.mjs'
import { readiness } from './host/readiness.mjs'
import { load, observe, origin, start, stop } from './host/room.mjs'
import { connect } from '../src/hub.ts'

/** @import { OpenCodeHost } from './host/open-code.mjs' */
/** @import { Control } from './host/control.mjs' */
/** @typedef {'raw' | 'direct' | 'code' | 'terminal' | 'skills'} Mode */

/** @typedef {Awaited<ReturnType<typeof inspect>>} PaintedForm */

const repo = resolve(import.meta.dirname, '../../..')
const packedOnly = process.argv.includes('--packed')
if (packedOnly) {
  assert.ok(
    !process.env.LUX_TEST_WHEELS && !process.env.LUX_TEST_PREVIOUS_WHEELS,
    'Choose packed or installer testing',
  )
} else {
  process.env.LUX_TEST_WHEELS = resolve(process.env.LUX_TEST_WHEELS ?? join(repo, 'dist'))
  assert.ok(
    !process.env.LUX_TEST_PREVIOUS_WHEELS || process.argv.includes('--tui'),
    'Upgrade testing requires --tui',
  )
}
const artifacts = join(repo, '.tmp/opencode')
mkdirSync(artifacts, { recursive: true })
const home = mkdtempSync(join(artifacts, 'private-'))
const state = join(home, 'stack.json')
function install() {
  const source = resolve(process.env.LUX_PLUGIN_SOURCE ?? join(import.meta.dirname, '..'))
  /** @param {...string} args */
  const npm = (...args) =>
    execFileSync(executable('npm'), args, {
      cwd: home,
      env: { HOME: home, PATH: process.env.PATH, npm_config_cache: join(artifacts, 'cache') },
      encoding: 'utf8',
      timeout: 180000,
    })
  const { filename, name, version } = packed(npm('pack', source, '--json', '--ignore-scripts'))
  npm(
    'install',
    '--prefix',
    home,
    '--prefer-offline',
    '--ignore-scripts',
    '--no-audit',
    '--no-fund',
    join(home, filename),
  )
  console.log(`Installed ${name}@${version} under Node ${process.version}`)
  return join(home, 'node_modules', name)
}
/** @param {...(string | number)} args */
function demo(...args) {
  return execFileSync(
    join(repo, '.venv/bin/python'),
    ['-m', 'tools.demo_stack', '--state', state, ...args.map(String)],
    {
      cwd: repo,
      env: { HOME: home, PATH: process.env.PATH, DEMO_OWNED_FRAME_GRACE_SECONDS: '1' },
      encoding: 'utf8',
      timeout: args[0] === 'start' ? 180000 : 45000,
    },
  )
}

const scene = { scene_id: 'report' }
const topic = 'form.submit.probe'
/** @param {string} owner */
function form(owner) {
  return {
    ...scene,
    frame_id: 'review',
    frame_title: `${owner} review`,
    elements: [
      { kind: 'text', id: 'status', content: `${owner} pending` },
      { kind: 'checkbox', id: 'approved', label: 'Approve' },
      {
        kind: 'button',
        id: 'submit',
        label: `Submit ${owner}`,
        publish: { topic, payload: { owner } },
      },
    ],
  }
}

/** Demonstrate the cross-session event theft possible with one shared transport.
 * @param {OpenCodeHost} host
 */
async function raw({ session, version }) {
  const [a, b] = await Promise.all([session('Alpha'), session('Beta')])
  assert.notEqual(a.id, b.id)
  await Promise.all(
    [a, b].map(async (s) =>
      assert.match(await s.call('topic_subscribe', { topic }), /subscribed:/),
    ),
  )
  assert.match(await a.call('scene_show', form('Alpha')), /shown:report/)
  await inspect(a, 'Alpha', 'pending')
  assert.match(await b.call('scene_show', form('Beta')), /shown:report/)
  const tree = await inspect(a, 'Beta', 'pending')
  demo('screenshot', join(artifacts, 'raw.png'))
  click(tree)
  assert.match(
    await a.call('topic_recv', { timeout_seconds: 2 }),
    /^event:form\.submit\.probe:.*Beta/,
  )
  assert.equal(await b.call('topic_recv'), 'none')
  console.log(
    `${version} raw HTTP: Alpha inspected Beta's form and took Beta's click; Beta received none`,
  )
}

/** @param {PaintedForm} tree @param {'submit' | 'approved'} [id] */
function click(tree, id = 'submit') {
  const rect = rectangle(tree.targets, id)
  demo(
    'click',
    Math.round(rect.x + rect.width / 2),
    Math.round(rect.y + rect.height / 2),
    '--expect-event',
  )
}

// Rooms tile the forms. Verify that none of their click targets overlap.
/** @param {PaintedForm[]} trees */
function checkTiles(trees) {
  const targets = trees.flatMap((tree) =>
    ['approved', 'submit'].map((id) => rectangle(tree.targets, id)),
  )
  for (const [i, a] of targets.entries()) {
    for (const b of targets.slice(i + 1)) {
      assert.ok(
        a.x + a.width <= b.x ||
          b.x + b.width <= a.x ||
          a.y + a.height <= b.y ||
          b.y + b.height <= a.y,
        'Overlapping form controls',
      )
    }
  }
}

/** The Hub can report the form before the Display has painted its controls.
 * @param {Control} s @param {string} owner @param {'pending' | 'ready'} [state]
 */
async function inspect(s, owner, state = 'ready') {
  const deadline = Date.now() + 8000
  do {
    const text = await afterShow(s, scene.scene_id)
    assert.ok(text.includes(`${owner} ${state}`), `Expected ${owner}'s ${state} form: ${text}`)
    const { elements, geometry } = inspectScene(text)
    const targets = geometry?.elements
    if (targets?.submit && targets.approved) {
      return { elements, targets }
    }
    await delay(100)
  } while (Date.now() < deadline)
  assert.fail(`No painted geometry for ${owner}`)
}

/** Check ownership with two plugin sessions and an independent MCP control.
 * @param {OpenCodeHost} host @param {string} url @param {Mode} mode
 */
async function native({ session, markers, cwd, version }, url, mode) {
  const control = process.argv.includes('--claude') ? withClaude : withControl
  await control(url, cwd, async (c) => {
    const { root } = load(state)
    const scenesForControl = async () => listing.parse(JSON.parse(await c.call('scene_ls')))
    const titles = async () => (await scenesForControl()).frames.map((f) => f.title).sort()
    const baseline = await titles()
    assert.deepEqual(baseline, ['Demo client', 'Terminal'])
    const [a, b] = await Promise.all([session('Alpha'), session('Beta')])
    assert.notEqual(a.id, b.id)
    /** @type {[Control, string][]} */
    const participants = [
      [a, 'Alpha'],
      [b, 'Beta'],
      [c, 'Claude'],
    ]
    await Promise.all(
      participants.map(async ([s, owner]) => {
        const menus = [{ label: owner, items: [{ label: 'Run', id: 'run' }] }]
        assert.equal(await s.call('menu_set', { menus }), 'ok')
        assert.match(await s.call('topic_subscribe', { topic }), /subscribed:form.submit.probe/)
        const lifetime = s === c ? 'detached' : 'owned'
        assert.match(
          await s.call('scene_show', { ...form(owner), frame_lifetime: lifetime }),
          /shown:report/,
        )
        await inspect(s, owner, 'pending')
        const patches = [{ id: 'status', set: { content: `${owner} ready` } }]
        assert.match(await s.call('scene_update', { ...scene, patches }), /shown:report/)
      }),
    )
    const frames = async () => {
      const current = await titles()
      for (const title of baseline) {
        assert.ok(current.includes(title))
        current.splice(current.indexOf(title), 1)
      }
      return current
    }
    assert.deepEqual(await frames(), ['Alpha review', 'Beta review', 'Claude review'])
    for (const name of ['menu_ls', 'session_ls']) {
      assert.match(await c.call(name), /Global inventory unavailable/)
    }
    const { menus } = await observe(root)
    assert.match(menus, /OpenCode · Alpha/)
    assert.match(menus, /OpenCode · Beta/)
    for (const [, name] of participants) {
      assert.ok(menus.includes(name), `Missing menu for ${name}: ${menus}`)
    }
    /** @type {PaintedForm[]} */
    const trees = []
    for (const [s, owner] of participants) {
      trees.push(await inspect(s, owner))
    }
    checkTiles(trees)
    const alpha = await inspect(a, 'Alpha')
    assert.match(await a.call('display_screenshot'), /Lux, \d+ x \d+/)
    demo('screenshot', join(artifacts, `${mode}.png`))
    click(alpha, 'approved')
    click(alpha)
    // A competing reader polls first, just as in the negative control.
    for (const s of [b, c]) {
      assert.equal(await s.call('topic_recv', { timeout_seconds: 0.2 }), 'none')
    }
    assert.match(
      await a.call('topic_recv', { timeout_seconds: 2 }),
      /^event:form\.submit\.probe:.*Alpha/,
    )
    assert.equal(await a.call('topic_recv'), 'none')
    for (const [s, owner] of participants) {
      const tree = await inspect(s, owner)
      assert.equal(tree.elements.find((e) => e.id === 'approved')?.resolved_props?.value, s === a)
    }
    demo('screenshot', join(artifacts, `${mode}-submitted.png`))
    // Leave Alpha's owned frame on screen. Closing the conversation must
    // remove it without an explicit scene_clear, preserving both siblings.
    const clientsForControl = async () => (await observe(root)).clients
    /** @param {z.infer<typeof roster>['clients']} clients */
    const subscribed = (clients) =>
      clients
        .filter((client) => client.subscribed_topics.includes(topic))
        .map((client) => client.connection_id)
    const before = subscribed(await clientsForControl())
    assert.equal(new Set(before).size, 3)
    const { frames: allFrames, scenes } = await scenesForControl()
    const key = allFrames.find((f) => f.title === 'Alpha review')?.scene_ids[0]
    assert.ok(key, 'Alpha review has no scene')
    const owner = scenes.find((s) => s.scene_id === key)?.owners[0]
    assert.ok(owner, 'Alpha review has no owner')
    assert.ok(before.includes(owner.connection_id))
    await a.remove()
    /** @param {z.infer<typeof roster>['clients']} clients */
    const connected = (clients) =>
      clients.some((client) => client.connection_id === owner.connection_id)
    for (let n = 0; n < 40 && connected(await clientsForControl()); n++) {
      await delay(100)
    }
    const remaining = await clientsForControl()
    assert.ok(!connected(remaining), 'Deleted session still connected')
    const after = subscribed(remaining)
    assert.equal(after.length, 2)
    assert.ok(
      before.every((id) => after.includes(id) === (id !== owner.connection_id)),
      'Wrong session removed',
    )
    for (let n = 0; n < 60 && (await frames()).includes('Alpha review'); n++) {
      await delay(100)
    }
    assert.deepEqual(await frames(), ['Beta review', 'Claude review'])
    const { menus: survivingMenus } = await observe(root)
    assert.ok(
      !survivingMenus.includes('Alpha') &&
        survivingMenus.includes('Beta') &&
        survivingMenus.includes('Claude'),
    )
    await inspect(b, 'Beta')
    await inspect(c, 'Claude')
    demo('screenshot', join(artifacts, `${mode}-after-delete.png`))
    const denied = await session('Denied', 'deny')
    assert.match(await denied.call('scene_show', form('Restricted')), /denied/i)
    assert.deepEqual(await frames(), ['Beta review', 'Claude review'])
    assert.equal(await b.call('scene_clear_all'), 'cleared')
    assert.deepEqual(await frames(), ['Claude review'])
    await inspect(c, 'Claude')
    writeFileSync(join(markers, 'disabled'), '')
    assert.match(await b.call('scene_show', form('Disabled')), /Lux is off/i)
    rmSync(join(markers, 'disabled'))
    assert.ok(!(await frames()).includes('Disabled review'))
    console.log(
      `${version} ${mode}: 3 distinct owners used report/review/run and ${topic}. Alpha alone received Submit; deletion retired Alpha’s menu and owned frame. Beta clear-all preserved Claude. Deny and disable refused.`,
    )
  })
}

/** @param {Mode} mode @param {string} [plugin] */
async function exercise(mode, plugin) {
  const { url, root } = start(state)
  try {
    if (mode === 'raw') {
      for (const source of [
        { terminal: '', pane: '' },
        { ...origin, pane: '%0' },
      ]) {
        const unplaced = await connect(new URL(url), undefined, source)
        try {
          const result = await unplaced.call(
            'topic_subscribe',
            { topic },
            AbortSignal.timeout(5000),
          )
          assert.equal(result.isError, true)
          assert.match(JSON.stringify(result.content), /Room access unavailable/)
        } finally {
          await unplaced.close()
        }
      }
    }
    if (mode === 'terminal') {
      execFileSync(process.execPath, ['--experimental-strip-types', 'test/policy.mjs', '--tui'], {
        cwd: join(repo, 'plugins/opencode'),
        stdio: 'inherit',
        timeout: 540000,
        env: {
          HOME: home,
          PATH: process.env.PATH,
          LUX_TEST_PLUGIN: plugin,
          LUX_TEST_WHEELS: process.env.LUX_TEST_WHEELS,
          LUX_TEST_PREVIOUS_WHEELS: process.env.LUX_TEST_PREVIOUS_WHEELS,
          UV_CACHE_DIR: process.env.UV_CACHE_DIR,
          UV_OFFLINE: process.env.UV_OFFLINE,
          LUX_OPENCODE_URL: url,
          LUX_TEST_STACK: state,
          LUX_TEST_SOCKET: join(root, 'run/display.sock'),
        },
      })
      return
    }
    // OpenCode discovers config up to the filesystem root. Keep the project
    // outside the developer checkout in the demo stack's private directory.
    await withHost(
      { root: join(root, mode), url, plugin, direct: mode !== 'code' },
      mode === 'skills'
        ? async (host) => {
            await visualSkills(host, demo, artifacts)
            await readiness(host, demo, artifacts)
          }
        : plugin
          ? (host) => native(host, url, mode)
          : raw,
    )
  } finally {
    stop(state)
  }
}

try {
  if (!process.argv.includes('--visual-only')) {
    await exercise('raw')
  }
  const plugin = packedOnly ? install() : process.env.LUX_TEST_WHEELS
  assert.ok(plugin)
  if (!process.argv.includes('--visual-only')) {
    await exercise('direct', plugin)
    await exercise('code', plugin)
    if (process.argv.includes('--tui')) {
      await exercise('terminal', plugin)
    }
  }
  await exercise('skills', plugin)
} finally {
  rmSync(home, { recursive: true, force: true })
}
