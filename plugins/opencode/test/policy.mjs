// Use an isolated demo Hub and private OpenCode home, including for the CLI.
import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, realpath, rm, unlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { OpenCode } from '@opencode/client'
import { connect, endpoint } from '../src/hub.ts'
import { Lux } from '../src/rpc.ts'
import { listing } from './probe-data.mjs'
import { installProduct } from './host/installer.mjs'
import { load, observe, origin, start, stop } from './host/room.mjs'

const parent = tmpdir().startsWith('/tmp/') ? tmpdir() : '/tmp'
const root = await realpath(await mkdtemp(join(parent, 'lux-policy-')))
const state = join(root, 'stack.json')
const stack = process.env.LUX_TEST_STACK ? load(process.env.LUX_TEST_STACK) : start(state)
const url = endpoint(stack.url)
assert.equal(url.hostname, '127.0.0.1')
assert.ok(url.port && url.port !== '8430', 'Use a private demo stack')
const home = join(root, 'home')
const repo = join(root, 'checkout')
const other = join(root, 'linked')
const location = { directory: join(repo, 'src') }
const plugin = process.env.LUX_TEST_PLUGIN ?? fileURLToPath(new URL('../', import.meta.url))
const wheel = process.env.LUX_TEST_WHEELS
const previousWheel = process.env.LUX_TEST_PREVIOUS_WHEELS
/** @type {NodeJS.ProcessEnv} */
const env = {
  HOME: home,
  PATH: process.env.PATH,
  OPENCODE_DISABLE_MODELS_FETCH: '1',
  PROBE_API_KEY: 'local-only',
  LUX_OPENCODE_URL: url.href,
  LUX_TERM_SESSION: origin.terminal,
  PUNT_TELEMETRY: 'off',
}
if (process.env.LUX_TEST_SOCKET) {
  env.LUX_SOCKET = process.env.LUX_TEST_SOCKET
}
/** @param {...string} args */
const git = (...args) => execFileSync(executable('git'), args, { env, cwd: root })

const hub = await connect(url, undefined, origin)

/** Keep the first successful observation so callers need not sample a changing screen twice.
 * @template T
 * @param {() => T | Promise<T>} probe
 * @param {string} label
 */
async function until(probe, label) {
  const deadline = AbortSignal.timeout(60000)
  while (!deadline.aborted) {
    const result = await probe()
    if (result) {
      return result
    }
    await delay(100)
  }
  throw Error(`Timed out waiting for ${label}`)
}

/** @param {'session_ls' | 'scene_ls' | 'room_status'} name @returns {Promise<unknown>} */
async function query(name) {
  const result = await hub.call(name, {}, AbortSignal.timeout(15000))
  const block = result.content[0]
  assert.ok(!result.isError && block?.type === 'text', `Expected text from ${name}`)
  /** @type {unknown} */
  const data = JSON.parse(block.text)
  return data
}

async function owners() {
  const { clients } = await observe(stack.root)
  return clients
    .filter((row) => row.identity?.repo === repo && row.identity.agent === 'opencode')
    .map((row) => row.connection_id)
    .sort()
}

/** @param {string} id */
async function terminal(id) {
  const socket = `lux-${randomUUID()}`
  /** @param {...string} args */
  const tmux = (...args) =>
    execFileSync(executable('tmux'), ['-L', socket, '-f', '/dev/null', ...args], {
      env: { ...env, TERM: 'xterm-256color' },
      cwd: location.directory,
      encoding: 'utf8',
    })
  const screen = () => tmux('capture-pane', '-p')
  // tmux only captures the screen and sends keystrokes. Give OpenCode a
  // separate PTY and its own launch environment, as a Lux terminal would.
  const standalone = [
    '/usr/bin/env',
    '-i',
    ...Object.entries(env).map(([name, value]) => `${name}=${value}`),
    'TERM=xterm-256color',
    `PROBE_SESSION=${id}`,
    '/usr/bin/script',
    '-qefc',
    'exec opencode --standalone --session "$PROBE_SESSION"',
    '/dev/null',
  ]
  tmux('new-session', '-d', '-x', '150', '-y', '40', ...standalone)
  try {
    tmux('set-option', '-w', 'remain-on-exit', 'on')
    async function restart() {
      // Killing the outer script PTY can leave an MCP lease behind. Exit the
      // application itself without changing the saved connection preference.
      tmux('send-keys', '/exit')
      await until(() => screen().includes('/exit'), 'exit command')
      tmux('send-keys', 'Enter')
      await until(
        () => tmux('display-message', '-p', '#{pane_dead}').trim() === '1',
        'standalone exit',
      )
      await until(async () => (await owners()).length === 0, 'prior owner departure')
      tmux('respawn-pane', ...standalone)
    }
    await until(
      () => screen().includes('ctrl+p') && screen().includes('Connected'),
      'terminal and MCP',
    )
    async function picker() {
      tmux('send-keys', '/lux')
      await until(() => screen().includes('Show or change Lux'), 'Lux command completion')
      tmux('send-keys', '/')
      await until(() => {
        const pane = screen()
        return (
          pane.includes('Open Lux controls') &&
          !pane.includes('Show or change Lux') &&
          pane.split('\n').some((line) => /^\s*┃\s+\/lux\/\s/.test(line))
        )
      }, 'picker completion')
      tmux('send-keys', 'Enter')
      await until(
        () => screen().includes('Lux controls') && screen().includes('Search Lux'),
        'native picker',
      )
    }
    await until(
      () => screen().includes('Disabled') && screen().includes('/lux/enable'),
      'disabled sidebar',
    )
    await picker()
    tmux('send-keys', 'Down', 'Escape')
    await until(() => !screen().includes('Search Lux'), 'dismiss picker')
    assert.equal((await owners()).length, 0)
    assert.ok(!screen().includes('Manager ·'))
    console.log('Native /lux/ picker opens and cancels without a command or owner')
    /** @param {string} name @param {string} [args] */
    async function submit(name, args) {
      const matches = () =>
        screen()
          .split('\n')
          .map((line) => line.slice(0, 106))
          .filter((line) => !line.includes('Manager ·') && line.includes('/lux/' + name)).length
      tmux('send-keys', '/lux')
      await until(() => screen().includes('Show or change Lux'), 'Lux completion')
      tmux('send-keys', '/' + name)
      await until(() => matches() >= 2, `/${name} completion`)
      tmux('send-keys', 'Enter')
      if (args !== undefined) {
        await until(() => matches() === 1, `/${name} argument prompt`)
        if (args) {
          tmux('send-keys', '-l', args)
        }
        tmux('send-keys', 'Enter')
      }
    }
    /** @type {[string, string][]} */
    const checks = [
      ['status', 'integration: off'],
      ['enable', 'integration: enabled'],
      ['connect', 'No scenes'],
      ['ping', 'pong rtt='],
    ]
    for (const [name, expected] of checks) {
      if (name === 'connect') {
        await until(
          () => screen().includes('Disconnected') && screen().includes('/lux/connect'),
          'connection action',
        )
      }
      await submit(name, name === 'enable' ? 'local' : undefined)
      const result = await until(
        () =>
          screen()
            .split('\n')
            .find((line) => line.includes(expected)),
        `${name} result`,
      )
      console.log(`Native /lux/${name}:`, result.trim())
    }
    const scenes = async () => listing.parse(await query('scene_ls')).scenes
    assert.match(JSON.stringify(await query('room_status')), /OpenCode /, 'TUI has no placement')
    await picker()
    tmux('send-keys', 'Enter')
    await until(() => {
      const pane = screen()
      assert.doesNotMatch(pane, /Check Lux activation and permissions for ping and session_ls/)
      return pane.includes('Display ready') && pane.includes('0 pending')
    }, 'authorized refresh')
    await picker()
    tmux('send-keys', 'Down', 'Enter')
    await until(() => screen().includes('Wait up to 30 seconds'), 'delivery options')
    tmux('send-keys', 'Down', 'Enter')
    await until(() => !screen().includes('Wait up to 30 seconds'), 'delivery preference')
    /** @param {string} title */
    async function switchTo(title) {
      tmux('send-keys', 'C-x', 'l')
      await until(
        () => screen().includes('Switch session') || screen().includes('Search sessions'),
        'session selector',
      )
      tmux('send-keys', '-l', title)
      await until(
        () =>
          screen()
            .split('\n')
            .some((line) => line.trimStart().startsWith('┃') && line.includes(title)),
        'filtered session',
      )
      tmux('send-keys', 'Enter')
      await until(
        () =>
          !screen().includes('Switch session') &&
          screen()
            .split('\n')
            .slice(1, 5)
            .some((line) => line.includes(title)),
        'session switch',
      )
    }
    await switchTo('PeerControls')
    await until(
      async () =>
        screen().includes('No scenes') &&
        screen().includes('Wake off') &&
        (await owners()).length === 2,
      'remembered connection for a new conversation',
    )
    await submit('disconnect')
    await until(
      async () => screen().includes('Disconnected') && (await owners()).length === 1,
      'disconnect keeps peer connected',
    )
    await switchTo('MainControls')
    await until(
      () => screen().includes('No scenes') && screen().includes('Wake off'),
      'connected owner on return',
    )
    await picker()
    tmux('send-keys', 'Enter')
    await until(() => screen().includes('0 pending'), 'fresh check on return')
    console.log(
      'New conversation connected automatically. Disconnect left the original owner connected.',
    )
    await submit('connect')
    await until(() => screen().includes('Lux connected'), 'explicit connect before reload')
    if (wheel && previousWheel) {
      const receipt = join(home, '.local/share/punt-labs/lux/registrations/opencode')
      const old = await readFile(receipt, 'utf8')
      const config = join(home, '.config/opencode/opencode.json')
      const before = await readFile(config)
      const prior = await owners()
      await installProduct(wheel, home, url.href, env.LUX_SOCKET)
      assert.notEqual(await readFile(receipt, 'utf8'), old)
      assert.deepEqual(await readFile(config), before)
      await restart()
      await until(async () => {
        const now = await owners()
        return screen().includes('No scenes') && now.length === 1 && now[0] !== prior[0]
      }, 'upgrade retained connection')
      console.log(
        'Installed upgrade preserved checkout configuration and restored the existing connection preference',
      )
    }
    await submit('wake-on')
    await until(() => screen().includes('Wake on'), 'explicit wake-on')
    if (wheel) {
      const receipt = join(home, '.local/share/punt-labs/lux/registrations/opencode')
      const target = await readFile(receipt, 'utf8')
      await installProduct(wheel, home, url.href, env.LUX_SOCKET)
      assert.equal(await readFile(receipt, 'utf8'), target)
    }
    const previous = await owners()
    tmux('send-keys', '/reload')
    await until(
      () =>
        screen()
          .split('\n')
          .filter((line) => line.includes('/reload')).length >= 2,
      'reload completion',
    )
    tmux('send-keys', 'Enter')
    await until(async () => {
      const now = await owners()
      return (
        !screen().includes('/reload') &&
        screen().includes('No scenes') &&
        now.length === 1 &&
        now[0] !== previous[0]
      )
    }, 'reload reconnects')
    await until(() => screen().includes('Wake on'), 'reload restores wake')
    console.log('Reload kept Lux connected and restored wake')
    const reloaded = await owners()
    await restart()
    let lastRestart = ''
    await until(async () => {
      const now = await owners()
      const ready = screen().includes('No scenes')
      const retained = now.some((owner) => reloaded.includes(owner))
      const status = `owners=${now.length} prior=${retained} ready=${ready}`
      if (status !== lastRestart) {
        console.log('Restart:', status)
        lastRestart = status
      }
      return ready && now.length === 1 && !retained
    }, 'restart reconnects')
    await until(() => screen().includes('Wake on'), 'restart restores wake')
    await submit('wake-off')
    await until(() => screen().includes('Wake off'), 'explicit wake-off')
    console.log('Terminal and server restart restored connection and wake under a fresh owner')
    await picker()
    tmux('send-keys', 'Down', 'Down', 'Enter')
    await until(() => screen().includes('▶ Lux (idle)'), 'collapsed sidebar')
    tmux('resize-window', '-x', '74')
    await until(
      () => screen().includes('Lux (idle)') && !screen().includes('▶ Lux'),
      'narrow composer',
    )
    tmux('resize-window', '-x', '150')
    await until(() => screen().includes('▶ Lux (idle)'), 'sidebar restored')
    await picker()
    tmux('send-keys', 'Down', 'Down', 'Enter')
    await until(
      () => screen().includes('▼ Lux') && screen().includes('No scenes'),
      'expanded sidebar',
    )
    console.log('Picker refreshed pending count, set delivery, collapsed and resized')
    const ownScene = async () =>
      (await scenes()).find(
        (scene) =>
          scene.local_id === 'native-test' && scene.owners.some((o) => o.identity?.repo === repo),
      )
    await submit(
      'scene-show',
      'native-test [{"kind":"text", "id":"note", "content":"First message"}] title="Release checklist" frame_lifetime=owned',
    )
    await until(ownScene, 'native scene')
    await until(
      () => screen().includes('1 scene') && screen().includes('Release checklist'),
      'live scene title',
    )
    console.log(
      screen()
        .split('\n')
        .map((line) => line.slice(108))
        .filter(Boolean)
        .join('\n'),
    )
    /** @param {string} label */
    function clickRow(label) {
      const lines = screen().split('\n')
      const y = lines.findIndex((line) => line.slice(108).includes(label))
      const row = lines[y]
      assert.ok(row, label)
      const x = row.lastIndexOf(label) + 1
      tmux('send-keys', '-l', `\x1b[<0;${x};${y + 1}M\x1b[<0;${x};${y + 1}m`)
    }
    clickRow('▼ Lux')
    await until(() => screen().includes('▶ Lux (1 scene)'), 'mouse collapse')
    clickRow('▶ Lux')
    await until(() => screen().includes('Release checklist'), 'mouse expand')
    console.log('Mouse toggled the titled scene list and one-line summary')
    await until(() => screen().includes('Manager · /lux/scene-show'), 'show entry')
    await submit('scene-update', 'native-test [{"id":"note", "set":{"content":"Revised message"}}]')
    await until(() => {
      const pane = screen()
      assert.doesNotMatch(pane, /scene update failed/)
      return pane.includes('Manager · /lux/scene-update')
    }, 'accepted patch')
    await submit('scene-inspect', 'native-test')
    await until(() => screen().includes('Revised message'), 'inspected content')
    tmux('send-keys', 'Escape')
    await until(() => !screen().includes('Revised message'), 'close inspection')
    if (env.LUX_SOCKET) {
      await submit('display-screenshot')
      await until(
        () => screen().includes('Painted frame') && screen().includes('PNG'),
        'screenshot preview',
      )
      console.log('Verified native painted-frame preview')
      tmux('send-keys', 'Enter')
      await until(() => !screen().includes('Painted frame'), 'close preview')
    }
    await submit('scene-clear', 'native-test')
    await until(async () => !(await ownScene()), 'scene clear')
    await until(() => screen().includes('No scenes'), 'cleared sidebar')
    await until(() => screen().includes('Manager · /lux/scene-clear'), 'clear entry')
    console.log('TUI show, JSON update, inspected revised content and cleared the same scene')
    await submit('topic-subscribe', 'temporary')
    await until(() => screen().includes('Subscribed.'), 'subscription')
    /** @param {'on' | 'off'} state */
    const wakeState = (state) =>
      until(() => {
        const pane = screen()
        assert.ok(
          !pane.includes('Wake this conversation') && !pane.includes('Turn on'),
          'unexpected wake dialog',
        )
        return pane
          .split('\n')
          .some((line) => line.includes(`Wake ${state}`) && line.includes('/lux/wake'))
      }, `wake ${state}`)
    clickRow('/lux/wake')
    await wakeState('on')
    await submit('wake')
    await wakeState('off')
    await submit('wake')
    await wakeState('on')
    clickRow('/lux/wake')
    await wakeState('off')
    console.log('Sidebar and /lux/wake each toggled on and off without a dialog')
    await submit('topic-publish', 'temporary {"value":"private-test-value"}')
    await until(() => screen().includes('Manager · /lux/topic-publish'), 'manual delivery')
    assert.doesNotMatch(screen(), /Event waiting|Not checked|Check Hub and Display/)
    assert.ok(!screen().includes('private-test-value'))
    await submit('topic-recv', '0')
    await until(
      () => screen().includes('private-test-value'),
      'event preserved until manual receive',
    )
    tmux('send-keys', 'Escape')
    await until(
      () => !screen().includes('private-test-value') && !screen().includes('Event waiting'),
      'inbox cleared',
    )
    console.log('Sidebar omitted inbox details; private event preserved for manual receive')
    await submit('topic-recv', '60')
    await until(() => screen().includes('Waiting for a Lux event'), 'receive')
    tmux('send-keys', 'Escape')
    await until(() => screen().includes('wait cancelled'), 'cancel receive')
    console.log('Escape cancelled a 60-second topic receive')
    await submit('disable', 'local')
    await until(
      async () => screen().includes('Manager · /lux/disable') && !(await owners()).length,
      'disable',
    )
    console.log('Native /lux/disable: integration: off')
  } catch (error) {
    console.error(screen())
    throw error
  } finally {
    tmux('kill-server')
  }
}

/** @param {import('@opencode/client').OpenCodeClient} client */
async function exercise(client) {
  const rpc = client.rpc(Lux)
  await until(
    async () =>
      (await client.plugin.list({ location })).data.some(
        (p) => p.id === 'lux' && p.state.status === 'active',
      ),
    'plugin',
  )
  /** @param {string} sessionID @param {'status' | 'ping' | 'disable' | 'enable'} verb */
  const run = async (sessionID, verb, where = location) => {
    await until(
      async () =>
        (await client.plugin.list({ location: where })).data.some(
          (p) => p.id === 'lux' && p.state.status === 'active',
        ),
      'location plugin',
    )
    /** @type {import('../src/rpc.ts').Action} */
    const action = verb === 'disable' || verb === 'enable' ? { verb, scope: 'local' } : { verb }
    const reply = await rpc
      .run({ sessionID, action, origin }, { location: where, signal: AbortSignal.timeout(60000) })
      .catch(
        /** @param {unknown} error */ (error) => {
          throw Error(`${verb} in ${where.directory}: ${String(error)}`, { cause: error })
        },
      )
    return reply.text
  }
  const permissions = /** @type {const} */ ([{ action: 'lux', resource: '*', effect: 'allow' }])
  const a = (await client.session.create({ location, permissions })).id
  const b = (
    await client.session.create({
      location,
      permissions: [...permissions, { action: 'lux', resource: 'ping', effect: 'deny' }],
    })
  ).id
  assert.match(await run(a, 'status'), /integration: off/)
  assert.match(await run(a, 'ping'), /off in this checkout/)
  assert.match(await run(a, 'enable'), /integration: enabled/)
  assert.match(await run(b, 'ping'), /denied/)
  assert.deepEqual(await owners(), [])
  assert.match(await run(a, 'ping'), /^pong/)
  const first = await owners()
  assert.equal(first.length, 1)
  console.log(
    'Off checkout and denied ping created no owner. Local enable and authorized ping:',
    first,
  )
  await client.session.shell({ sessionID: a, command: 'pwd' })
  const fork = (await client.session.fork({ sessionID: a })).id
  await client.session.update({ sessionID: fork, permissions })
  assert.match(await run(fork, 'ping'), /^pong/)
  const both = await owners()
  assert.equal(both.length, 2)
  await client.session.update({ sessionID: fork, archived: true })
  await until(async () => (await owners()).length === 1, 'archive cleanup')
  assert.deepEqual(await owners(), first)
  assert.match(await run(fork, 'ping'), /Inactive/)
  await client.session.update({ sessionID: fork, archived: false })
  assert.match(await run(fork, 'ping'), /^pong/)
  const resumed = await owners()
  assert.equal(resumed.length, 2)
  assert.notDeepEqual(resumed, both)
  console.log(
    'Fork, archive, restore: original owner unchanged, restored owner fresh:',
    both,
    resumed,
  )
  await client.session.move({ sessionID: fork, directory: other })
  await until(async () => (await owners()).length === 1, 'move cleanup')
  assert.deepEqual(await owners(), first)
  assert.match(await run(fork, 'ping', { directory: other }), /off in this checkout/)
  assert.match(await run(a, 'ping'), /^pong/)
  console.log('Move to disabled linked worktree refused. Original still responds.')
  await client.session.remove({ sessionID: a })
  await until(async () => !(await owners()).length, 'delete cleanup')
  await client.session.update({ sessionID: b, permissions })
  assert.match(await run(b, 'ping'), /^pong/)
  const disabled = join(repo, '.punt-labs/local/lux/disabled')
  await writeFile(disabled, '')
  await unlink(disabled)
  await until(async () => !(await owners()).length, 'quick disable and re-enable between calls')
  assert.match(await run(b, 'ping'), /^pong/)
  await writeFile(disabled, '')
  await until(async () => !(await owners()).length, 'external disable with an idle conversation')
  await unlink(disabled)
  assert.match(await run(b, 'ping'), /^pong/)
  assert.match(await run(b, 'disable'), /integration: off/)
  assert.match(await run(b, 'ping'), /off in this checkout/)
  await until(async () => !(await owners()).length, 'disable cleanup')
  assert.equal(await readFile(join(repo, '.claude/settings.local.json'), 'utf8'), '{}')
  console.log('Delete and disable removed all owned sessions. Claude settings unchanged.')
  await client.session.create({ location, permissions, title: 'PeerControls' })
  return (await client.session.create({ location, permissions, title: 'MainControls' })).id
}

/** @type {import('node:child_process').ChildProcessWithoutNullStreams | undefined} */
let child
try {
  assert.match(JSON.stringify(await query('session_ls')), /Global inventory unavailable/)
  await mkdir(join(home, '.config/opencode'), { recursive: true })
  await writeFile(
    join(home, '.config/opencode/opencode.json'),
    JSON.stringify({
      plugins: wheel ? [] : [plugin],
      model: 'probe/test',
      providers: {
        probe: {
          name: 'Probe',
          package: '@opencode/ai/providers/openai-compatible',
          env: ['PROBE_API_KEY'],
          settings: { baseURL: 'http://127.0.0.1:1/v1' },
          models: { test: { name: 'Test' } },
        },
      },
    }),
  )
  if (wheel) {
    await installProduct(previousWheel ?? wheel, home, url.href, env.LUX_SOCKET)
  }
  git('init', '-q', repo)
  await mkdir(location.directory)
  await mkdir(join(repo, '.claude'))
  await writeFile(join(repo, '.claude/settings.local.json'), '{}')
  await writeFile(join(repo, '.gitignore'), '.punt-labs/local/\n')
  git('-C', repo, 'add', '.gitignore')
  git(
    '-C',
    repo,
    '-c',
    'user.name=Test',
    '-c',
    'user.email=test@example.com',
    'commit',
    '-qm',
    'test',
  )
  git('-C', repo, 'worktree', 'add', '-q', '--detach', other)
  child = spawn(executable('opencode'), ['serve', '--hostname', '127.0.0.1', '--port', '0'], {
    cwd: location.directory,
    env,
  })
  let output = ''
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding('utf8').on(
      'data',
      /** @param {string} data */ (data) => {
        output += data
      },
    )
  }
  const baseUrl = await until(
    () => output.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0],
    'private server',
  )
  const password = await until(() => output.match(/server password (\S+)/)?.[1], 'private login')
  const id = await exercise(
    OpenCode.make({
      baseUrl,
      headers: {
        Authorization: `Basic ${Buffer.from(`opencode:${password}`).toString('base64')}`,
      },
    }),
  )
  if (process.argv.includes('--tui')) {
    const exit = once(child, 'exit')
    child.kill()
    await exit
    await terminal(id)
  }
} finally {
  if (child && child.exitCode === null && child.signalCode === null) {
    const exit = once(child, 'exit')
    child.kill()
    await exit
  }
  await hub.close()
  if (!process.env.LUX_TEST_STACK) {
    stop(state)
  }
  // The standalone TUI can finish writing its state after tmux exits.
  await rm(root, { recursive: true, force: true, maxRetries: 6, retryDelay: 100 })
}
