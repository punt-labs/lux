import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { endpoint } from '../src/hub.ts'
import { command, Lux } from '../src/rpc.ts'
import { withHost } from './host/open-code.mjs'

const url = endpoint()
assert.ok(url.port && url.port !== '8430', 'Use a private demo Hub')
const root = await mkdtemp('/tmp/lux-manager-')
const plugin = fileURLToPath(new URL('../', import.meta.url))
try {
  await withHost({ root, plugin, url: url.href, direct: false }, async ({ client, session, location }) => {
    const rpc = client.rpc(Lux)
    const a = await session('Manager')
    const b = await session('Peer')
    const run = async (verb, input = '') => rpc.run({ sessionID: a.id, action: command('lux/' + verb, input) },
      { location, signal: AbortSignal.timeout(90000) })
    const scene = { scene_id: 'report' }
    const inbox = async s => (await client.session.inbox.list({ sessionID: s.id })).map(m => m.payload.text)
    const show = await run('scene-show', 'report [{"kind":"text", "id":"note", "content":"Manager value"}] title="Build status"')
    assert.equal(show.error, false, show.text)
    assert.equal((await inbox(a)).filter(text => text.includes('/lux/scene-show')).length, 1)
    assert.equal((await inbox(b)).length, 0)
    assert.deepEqual((await client.message.list({ sessionID: a.id })).data, [])
    assert.match(await a.call('scene_inspect', scene), /Manager value/)
    assert.match(await b.call('scene_inspect', scene), /not_found/)
    const choices = async (s, kind) => (await rpc.choices({ sessionID: s.id, kind }, { location })).names
    assert.deepEqual(await choices(a, 'scene'), ['report'])
    assert.deepEqual(await choices(a, 'frame'), ['report'])
    assert.deepEqual(await choices(b, 'scene'), [])
    const messages = (await client.message.list({ sessionID: a.id })).data
    assert.equal(messages.filter(m => m.type === 'synthetic' && JSON.stringify(m).includes('/lux/scene-show')).length, 1)
    assert.match(await a.call('scene_update', { ...scene, patches: [{ id: 'note', set: { content: 'Agent value' } }] }), /shown:/)
    const inspected = await run('scene-inspect', 'report')
    assert.match(inspected.text, /Agent value/)
    assert.equal((await run('scene-update', 'report [{"id":"note", "set":{"content":"Final value"}}]')).error, false)
    assert.match(await a.call('scene_inspect', scene), /Final value/)
    assert.equal((await run('scene-clear', 'report')).error, false)
    assert.match(await a.call('scene_inspect', scene), /not_found/)
    assert.equal((await run('scene-inspect', 'report')).error, true)
    console.log('Native manager and agent shared a scene across show, inspect, patch and clear. Peer saw none. One history entry; no model turn.')
    assert.equal((await run('topic-subscribe', 'build.test')).error, false)
    assert.deepEqual(await choices(a, 'topic'), ['build.test'])
    assert.equal((await run('topic-publish', 'build.test {"job": "test run"}')).error, false)
    const snapshot = async s => rpc.snapshot({ sessionID: s.id }, { location, signal: AbortSignal.timeout(30000) })
    const first = await snapshot(a), peer = await snapshot(b)
    assert.match(first.owner, /^[a-f0-9]{6}$/)
    assert.notEqual(first.owner, peer.owner)
    assert.deepEqual(first, { display: 'ready', pending: 1, owner: first.owner })
    assert.deepEqual(peer, { display: 'ready', pending: 0, owner: peer.owner })
    const denied = await session('Denied', 'deny')
    await assert.rejects(snapshot(denied))
    assert.match(await a.call('topic_recv'), /test run/)
    assert.equal((await snapshot(a)).pending, 0)
    assert.equal(await a.call('topic_recv'), 'none')
    assert.equal((await run('topic-unsubscribe', 'build.test')).error, false)
    assert.match((await run('session-identify', 'mcp-session impostor')).text, /manages/)
    assert.match((await run('callback-register', 'hello My callback')).text, /applet/)
    assert.match((await run('service-register', 'example')).text, /applet/)
    console.log('Manager topic delivered exactly once. Unsupported identity and service actions refused.')
  })
} finally { await rm(root, { recursive: true, force: true }) }
