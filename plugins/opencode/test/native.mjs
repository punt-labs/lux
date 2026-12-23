import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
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
    const sidebar = s => rpc.sidebar({sessionID:s.id},{location})
    const connect = s => rpc.connect({sessionID:s.id},{location})
    assert.deepEqual(await sidebar(a),{status:'disconnected',wake:false,scenes:[]})
    assert.equal((await connect(a)).status,'connected')
    assert.equal((await sidebar(b)).status,'disconnected')
    const run = async (verb, input = '') => rpc.run({ sessionID: a.id, action: command('lux/' + verb, input) },
      { location, signal: AbortSignal.timeout(90000) })
    const scene = { scene_id: 'report' }
    const inbox = async s => (await client.session.inbox.list({ sessionID: s.id })).map(m => m.payload.text)
    const show = await run('scene-show', 'report [{"kind":"text", "id":"note", "content":"Manager value"}] title="Build status"')
    assert.equal(show.error, false, show.text)
    assert.deepEqual((await sidebar(a)).scenes,['Build status'])
    assert.deepEqual((await connect(a)).scenes,['Build status'])
    assert.deepEqual((await sidebar(b)).scenes,[])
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
    assert.deepEqual((await sidebar(a)).scenes,[])
    assert.match(await a.call('scene_inspect', scene), /not_found/)
    assert.equal((await run('scene-inspect', 'report')).error, true)
    console.log('Native manager and agent shared a scene across show, inspect, patch and clear. Peer saw none. One history entry; no model turn.')
    assert.equal((await run('topic-subscribe', 'build.test')).error, false)
    assert.deepEqual(await choices(a, 'topic'), ['build.test'])
    const pending = async s => (await rpc.pending({sessionID:s.id}, {location})).pending
    assert.equal(await pending(a), false)
    const wake = async (s, enabled) => (await rpc.wake({sessionID:s.id, enabled}, {location})).enabled
    assert.equal(await wake(a), false)
    assert.equal(await wake(a,true), true)
    assert.equal(await wake(b), false)
    assert.equal(await wake(a,false), false)
    const changes = []
    const stop = new AbortController()
    const events = (async () => {
      for await (const event of rpc.events.subscribe('inbox', {signal:stop.signal})) changes.push(event.data)
    })()
    try {
      assert.equal((await run('topic-publish', 'build.test {"job": "test run"}')).error, false)
      const signal = AbortSignal.timeout(10000)
      while (!changes.length) await delay(40, undefined, {signal})
      assert.deepEqual(changes, [{sessionID:a.id}])
      assert.equal(await pending(a), true)
      assert.equal(await pending(b), false)
    } finally {
      stop.abort()
      await events.catch(error => { if (error.name !== 'AbortError') throw error })
    }
    const snapshot = async s => rpc.snapshot({ sessionID: s.id }, { location, signal: AbortSignal.timeout(30000) })
    const first = await snapshot(a), peer = await snapshot(b)
    assert.match(first.owner, /^[a-f0-9]{6}$/)
    assert.notEqual(first.owner, peer.owner)
    assert.deepEqual(first, { display: 'ready', pending: 1, owner: first.owner })
    assert.deepEqual(peer, { display: 'ready', pending: 0, owner: peer.owner })
    const denied = await session('Denied', 'deny')
    await assert.rejects(connect(denied))
    assert.equal((await sidebar(denied)).status,'disconnected')
    await assert.rejects(snapshot(denied))
    assert.match(await a.call('topic_recv'), /test run/)
    assert.equal(await pending(a), false)
    const resumed = async s => (await client.message.list({ sessionID:s.id })).data.filter(m =>
      m.type === 'synthetic' && JSON.stringify(m).includes('Lux input is waiting'))
    assert.equal(await wake(a,true), true)
    assert.equal((await run('topic-publish','build.test {"job":"private result"}')).error,false)
    const deadline = AbortSignal.timeout(8000)
    while (!(await resumed(a)).length) await delay(50,undefined,{signal:deadline})
    await client.experimental.session.wait({sessionID:a.id},{signal:deadline})
    assert.equal((await resumed(a)).length,1)
    assert.doesNotMatch(JSON.stringify(await resumed(a)),/private result|build\.test/)
    assert.equal((await resumed(b)).length,0)
    assert.equal(await wake(a,false),false)
    assert.equal(await wake(a,true),true)
    await delay(500)
    assert.equal((await resumed(a)).length,1,'a new grant cannot replay an attempted revision')
    assert.equal(await wake(a,false),false)
    assert.match(await a.call('topic_recv'),/private result/)
    assert.equal((await snapshot(a)).pending, 0)
    assert.equal(await a.call('topic_recv'), 'none')
    assert.equal((await run('topic-unsubscribe', 'build.test')).error, false)
    assert.match((await run('session-identify', 'mcp-session impostor')).text, /manages/)
    assert.match((await run('callback-register', 'hello My callback')).text, /applet/)
    assert.match((await run('service-register', 'example')).text, /applet/)
    assert.equal(await a.call('scene_table',{scene_id:'jobs',title:'Jobs',columns:['Job'],rows:[['A']],
      frame:{frame_id:'results',ttl_seconds:3}}),'shown:jobs')
    assert.deepEqual((await sidebar(a)).scenes,['Jobs'])
    const expiry = AbortSignal.timeout(10000)
    while ((await sidebar(a)).scenes.length) await delay(100,undefined,{signal:expiry})
    assert.match(await a.call('scene_inspect',{scene_id:'jobs'}),/not_found/)
    console.log('Queued input woke once across consent changes; the expiring table left the sidebar')
    console.log('Manager topic delivered exactly once. Unsupported identity and service actions refused.')
  })
} finally { await rm(root, { recursive: true, force: true }) }
