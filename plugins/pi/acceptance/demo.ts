/** Drive only a private demo stack's Hub. The real Pi host is tested separately in wake.test.ts. */
import assert from 'node:assert/strict'
import { lstat, readFile, realpath } from 'node:fs/promises'
import { basename, join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

function record(value: unknown): Record<string, unknown> {
  assert.ok(value && typeof value === 'object' && !Array.isArray(value))
  return Object.fromEntries(Object.entries(value))
}

const requested = process.argv[2] ?? ''
const nameOfStack = basename(requested)
const guidance = 'Supply the private root printed by make demo-stack'
assert.match(nameOfStack, /^lux-demo-[\w-]+$/, guidance)
const root = join('/tmp', nameOfStack)
assert.equal(requested, root, guidance)
const directory = await lstat(root)
assert.ok(
  directory.isDirectory() && directory.uid === process.getuid?.() && (directory.mode & 0o077) === 0,
  guidance,
)
const file = join(root, 'state.json')
assert.ok((await lstat(file)).isFile(), 'Expected a regular demo state file')
const state = record(JSON.parse(await readFile(file, 'utf8')))
assert.equal(state.root, root)
const port = state.hub_port
assert.ok(typeof port === 'number' && Number.isInteger(port) && port > 1024 && port <= 65535 && port !== 8430)
const pid = record(record(state.processes).hub).pid
assert.ok(typeof pid === 'number' && Number.isSafeInteger(pid) && pid > 1)
process.kill(pid, 0)
assert.ok((await lstat(join(root, 'run/display.sock'))).isSocket())
const url = `http://127.0.0.1:${port}/mcp`
const headers = new Headers({
  'content-type': 'application/json',
  accept: 'application/json, text/event-stream',
})
let sequence = 0

async function rpc(method: string, params: object): Promise<Record<string, unknown>> {
  const id = method === 'notifications/initialized' ? undefined : ++sequence
  const response = await fetch(url, {
    method: 'POST',
    headers,
    redirect: 'error',
    signal: AbortSignal.timeout(10000),
    body: JSON.stringify({ jsonrpc: '2.0', id, method, params }),
  })
  assert.ok(response.ok, `${method}: HTTP ${response.status}`)
  if (method === 'initialize') {
    const session = response.headers.get('mcp-session-id')
    assert.ok(session)
    headers.set('mcp-session-id', session)
    headers.set('mcp-protocol-version', '2025-06-18')
  }
  const body = await response.text()
  if (id === undefined) return {}
  const data =
    body
      .split(/\r?\n/)
      .find((line: string): boolean => line.startsWith('data:'))
      ?.slice(5) ?? body
  const reply = record(JSON.parse(data))
  assert.equal(reply.id, id)
  assert.equal(reply.error, undefined)
  return record(reply.result)
}

async function call(name: string, args: object = {}): Promise<string> {
  const result = await rpc('tools/call', { name, arguments: args })
  assert.ok(Array.isArray(result.content))
  const text = record(result.content[0]).text
  assert.ok(typeof text === 'string')
  assert.ok(!result.isError, `${name}: ${text}`)
  return text
}

const scene_id = 'pi-hub-demo'
const topic = 'board.pick'
const name = `Pi ${process.pid}`
const friendly = 'Pi · Board design'
try {
  await rpc('initialize', {
    protocolVersion: '2025-06-18',
    capabilities: {},
    clientInfo: { name: 'lux-pi-demo', version: '1' },
  })
  await rpc('notifications/initialized', {})
  assert.equal(
    await call('session_identify', { kind: 'mcp-session', agent: 'pi', name, friendly }),
    `identified:${name}`,
  )
  console.log(await call('status', { repo: await realpath('.') }))
  assert.match(await call('ping'), /^pong/)
  assert.equal(await call('topic_subscribe', { topic }), `subscribed:${topic}`)
  const button = {
    kind: 'button',
    id: 'center',
    label: 'Play center',
    publish: { topic, payload: { cell: 5 } },
  }
  assert.equal(
    await call('scene_show', {
      scene_id,
      title: 'Pi demo',
      elements: [button],
      frame_flags: { floating: true },
    }),
    `shown:${scene_id}`,
  )
  try {
    await delay(750)
    const roster = await call('scene_ls')
    assert.ok(roster.includes(scene_id) && roster.includes(name))
    const detail = record(JSON.parse(await call('scene_inspect', { scene_id, want_geometry: true })))
    assert.equal(detail.kind, 'ok')
    assert.ok(record(record(detail.geometry).elements).center)
    console.log('Hub owner and painted button verified:', friendly, scene_id)
    assert.equal(await call('topic_publish', { topic, payload: { cell: 5 } }), 'delivered:1')
    assert.match(await call('topic_recv'), /^event:board\.pick:.*"cell":\s*5/)
    assert.equal(await call('topic_recv'), 'none')
    assert.equal(
      await call('scene_update', {
        scene_id,
        patches: [{ id: 'center', set: { label: 'X', disabled: true } }],
      }),
      `shown:${scene_id}`,
    )
    await delay(500)
    const updated = await call('scene_inspect', { scene_id })
    assert.match(updated, /"label":\s*"X"/)
    assert.ok((await call('display_info', { part: 'state' })).includes(scene_id))
    console.log('Single delivery, empty inbox, updated scene and Display state verified.')
  } finally {
    assert.equal(await call('scene_clear', { scene_id }), 'cleared')
  }
  assert.equal(await call('topic_unsubscribe', { topic }), `unsubscribed:${topic}`)
  assert.ok(!(await call('scene_ls')).includes(scene_id))
  console.log('Scene cleared and subscription removed.')
} finally {
  if (headers.has('mcp-session-id')) {
    const closed = await fetch(url, {
      method: 'DELETE',
      headers,
      redirect: 'error',
      signal: AbortSignal.timeout(5000),
    })
    assert.ok(closed.ok)
  }
}
