// Real OpenCode, private Hub and no operator Display. Only the idle duration
// and model are controlled; the transport, lifetime callbacks and store are real.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, mkdir, readFile, rm } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { z } from 'zod'
import { withHost } from './host/open-code.mjs'
import { Lux } from '../src/rpc.ts'
import { origin } from './host/room.mjs'

const root = await mkdtemp('/tmp/lux-recover-')
const repo = resolve(import.meta.dirname, '../../..')
const plugin = resolve(import.meta.dirname, '..')
const scene = { scene_id: 'pending' }
const topic = { topic: 'form.reconnect' }
/** @type {import('node:child_process').ChildProcess | undefined} */
let child
let port = 0
let transportFailure = false

/** @param {() => Promise<boolean>} probe @param {string} label */
async function until(probe, label) {
  for (let i = 0; i < 200; ++i) {
    if (await probe()) {
      return
    }
    await delay(100)
  }
  throw Error(`Timeout: ${label}`)
}

/** Bind the replacement Hub to the original port so the same client can reconnect.
 * @param {string} home @param {number} seconds
 */
async function start(home, seconds) {
  const run = join(home, 'run')
  await mkdir(run, { recursive: true, mode: 0o700 })
  const bootstrap = `
from pathlib import Path
from tests.placed_terminal import placed_terminal
from punt_lux.hub import mcp_transport, luxd, session_lease
from punt_lux.hub.inbox_queue import WaitCall
mcp_transport.SESSION_IDLE_TIMEOUT_SECONDS = ${seconds}
session_lease._TTL_BY_KIND['mcp-session'] = 22.0
original = WaitCall.run
async def observe(self, timeout):
    if timeout == 60:
        Path('parked').touch()
    try:
        return await original(self, timeout)
    finally:
        if timeout == 60:
            Path('released').touch()
WaitCall.run = observe
with placed_terminal(lease_ttl=1800):
    luxd.main()`
  const hub = spawn(join(repo, '.venv/bin/python'), ['-c', bootstrap, '--port', String(port)], {
    cwd: home,
    env: {
      HOME: home,
      PYTHONPATH: repo,
      XDG_RUNTIME_DIR: run,
      LUX_SOCKET: join(run, 'isolated.sock'),
      PUNT_TELEMETRY: 'off',
      PATH: process.env.PATH,
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  let tail = ''
  hub.stderr.setEncoding('utf8').on('data', (/** @type {string} */ chunk) => {
    process.stderr.write(chunk)
    const output = tail + chunk
    if (
      /anyio\.ClosedResourceError|Unexpected ASGI message|Error handling POST request/.test(output)
    ) {
      transportFailure = true
    }
    tail = output.slice(-80)
  })
  child = hub
  await until(async () => {
    assert.equal(hub.exitCode, null, 'Hub exited')
    try {
      const bound = Number(await readFile(join(home, '.punt-labs/lux/hub.port'), 'utf8'))
      if (!bound) {
        return false
      }
      if (port) {
        assert.equal(bound, port)
      }
      port = bound
      return true
    } catch (error) {
      if (error instanceof Error && 'code' in error && error.code === 'ENOENT') {
        return false
      }
      throw error
    }
  }, 'private Hub')
}

async function stop() {
  if (!child || child.exitCode !== null || child.signalCode) {
    return
  }
  const exit = once(child, 'exit')
  child.kill('SIGKILL') // Only the child created here, to reproduce a Hub crash.
  await exit
}

/** @param {import('./host/open-code.mjs').OpenCodeHost} host */
async function exercise({ session, client, location, crash }) {
  const a = await session('Owner')
  const profile = crypto.randomUUID()
  const request = { sessionID: a.id, profile }
  const reconnect = () =>
    client
      .rpc(Lux)
      .connect(
        { ...request, origin, automatic: true },
        { location, signal: AbortSignal.timeout(10000) },
      )
  await client.rpc(Lux).connect(request, { location })
  /** @param {boolean} [enabled] */
  const wake = async (enabled) =>
    (await client.rpc(Lux).wake({ sessionID: a.id, enabled }, { location })).enabled
  await a.call('topic_subscribe', topic)
  const form = {
    ...scene,
    frame_id: 'form',
    frame_lifetime: 'owned',
    elements: [{ kind: 'input_text', id: 'answer', label: 'Answer', value: 'in progress' }],
  }
  assert.match(await a.call('scene_show', form), /shown:pending/)
  assert.match(await a.call('scene_inspect', scene), /in progress/)
  /** @param {'parked' | 'released'} name */
  const observed = (name) =>
    readFile(join(root, 'original', name)).then(
      () => true,
      () => false,
    )
  await a.call('topic_recv', { timeout_seconds: 60 }, () =>
    until(() => observed('parked'), 'Hub parked receive'),
  )
  await until(() => observed('released'), 'Hub cancelled receive')
  assert.match(await a.call('scene_inspect', scene), /in progress/)
  assert.equal(await a.call('topic_publish', topic), 'delivered:1')
  assert.match(await a.call('topic_recv', { timeout_seconds: 2 }), /event:form.reconnect/)
  assert.equal(await a.call('topic_recv'), 'none')
  console.log('Interrupt retained the form and subscription in the same conversation')
  // The registry sweeps every 15s. Cross the shortened 22s lease and two
  // sweep boundaries, with no MCP requests to refresh this client.
  await delay(32000)
  assert.equal(await a.call('topic_publish', topic), 'delivered:1')
  assert.match(await a.call('topic_recv'), /event:form.reconnect/)
  assert.match(await a.call('scene_inspect', scene), /in progress/)
  console.log('Idle conversation retained its form and subscription beyond the Hub lease')
  assert.equal(await wake(true), true)
  await stop()
  await until(async () => !(await wake()), 'disconnect revokes wake')
  const late = await session('Late Hub')
  const lateRequest = { sessionID: late.id, profile: crypto.randomUUID() }
  await assert.rejects(client.rpc(Lux).connect(lateRequest, { location }))
  await start(join(root, 'replacement'), 5)
  assert.notEqual(
    (await client.rpc(Lux).connect({ ...lateRequest, origin, automatic: true }, { location }))
      .status,
    'disconnected',
  )
  await client.rpc(Lux).disconnect(lateRequest, { location })
  assert.equal(
    (await client.rpc(Lux).connect({ ...lateRequest, origin, automatic: true }, { location }))
      .status,
    'disconnected',
  )
  console.log(
    'Cold start kept the connect request through an outage. Disconnect cancelled recovery.',
  )
  const uncertain = await a.call('scene_update', {
    ...scene,
    patches: [{ id: 'answer', set: { value: 'late' } }],
  })
  assert.match(uncertain, /Delivery is uncertain/)
  assert.match(await a.call('scene_inspect', scene), /not_found/)
  assert.equal(await wake(), true, 'a fresh owner must restore the saved wake choice')
  assert.equal(await a.call('topic_recv'), 'none', 'the saved subscription is active again')
  console.log(
    'Hub crash with pending form: explicit connection loss, no replay, fresh owner sees not_found',
  )
  assert.match(await a.call('topic_subscribe', topic), /subscribed/)
  assert.match(await a.call('scene_show', form), /shown:pending/)
  assert.equal(await wake(true), true)
  // This private server hosts only the probe checkout. Reload takes no location argument.
  await client.location.reload()
  await until(
    async () =>
      (await client.mcp.list({ location })).data.some(
        (server) => server.name === 'lux' && server.status.status === 'connected',
      ),
    'reload',
  )
  assert.notEqual((await reconnect()).status, 'disconnected')
  assert.equal(
    (await client.rpc(Lux).connect({ ...lateRequest, origin, automatic: true }, { location }))
      .status,
    'disconnected',
  )
  assert.equal(await wake(), true)
  assert.equal(await a.call('topic_recv'), 'none')
  assert.equal(await wake(false), false)
  assert.equal(await a.call('topic_publish', topic), 'delivered:1')
  assert.match(await a.call('topic_recv'), /event:form.reconnect/)
  assert.match(await a.call('topic_unsubscribe', topic), /unsubscribed/)
  await client.rpc(Lux).disconnect(request, { location })
  await client.rpc(Lux).connect({ ...request, origin }, { location })
  assert.equal(await wake(), false)
  assert.equal(await a.call('topic_publish', topic), 'delivered:0')
  console.log(
    'Hub crash and OpenCode reload restored wake and topics. Explicit off and unsubscribe survived reconnect.',
  )
  assert.match(await a.call('topic_subscribe', topic), /subscribed/)
  assert.equal(await a.call('topic_recv'), 'none')
  const health = z.object({ sessions: z.int().nonnegative() })
  const count = async () => {
    const response = await fetch(`http://127.0.0.1:${port}/health`)
    assert.ok(response.ok, `Health check failed: ${response.status}`)
    return health.parse(await response.json()).sessions
  }
  assert.equal(await count(), 1)
  // An open SDK GET counts as activity. Only a vanished host stops renewing.
  await crash()
  await until(async () => (await count()) === 0, 'MCP idle expiry')
  console.log('OpenCode crash: Hub reaped the vanished session after the test idle timeout')
}

try {
  await start(join(root, 'original'), 1800)
  await withHost(
    { root: join(root, 'host'), plugin, direct: true, url: `http://127.0.0.1:${port}/mcp` },
    exercise,
  )
} finally {
  await stop()
  await rm(root, { recursive: true, force: true })
}
assert.equal(transportFailure, false, 'MCP transport failed during recovery')
