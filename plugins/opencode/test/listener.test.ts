/** Exercise the actual WebSocket client without a user's Hub or credentials. */
import assert from 'node:assert/strict'
import { once } from 'node:events'
import test from 'node:test'
import { WebSocketServer } from 'ws'
import { listen } from '../src/listener.ts'

const identity = {
  kind: 'mcp-session',
  name: 'fixture',
  repo: '/fixture',
  host: 'localhost',
  agent: 'opencode',
} as const
for (const negotiated of ['lux.mcp-inbox.scenes', 'lux.mcp-inbox.notify', 'lux.mcp-inbox']) {
  test(
    `listener negotiates ${negotiated}, rejects service calls and retires stale state`,
    { timeout: 6000 },
    async (t) => {
      const server = new WebSocketServer({
        host: '127.0.0.1',
        port: 0,
        handleProtocols: () => negotiated,
      })
      t.after(() => {
        for (const client of server.clients) {
          client.terminate()
        }
        server.close()
      })
      await once(server, 'listening')
      const address = server.address()
      assert.ok(address && typeof address !== 'string')
      const incoming = once(server, 'connection')
      t.mock.timers.enable({ apis: ['setInterval'] })
      const opening = listen(new URL(`http://127.0.0.1:${address.port}/mcp`), identity)
      const [socket] = (await incoming) as [import('ws').WebSocket]
      socket.send(JSON.stringify({ kind: 'ready', connection_id: '0123456789abcdef' }))
      const listener = await opening
      const renewal = once(socket, 'message')
      t.mock.timers.tick(15000)
      const [renew] = (await renewal) as [Buffer]
      assert.deepEqual(JSON.parse(renew.toString()), { kind: 'renew' })
      assert.equal(listener.mcp.searchParams.get('session_key'), '0123456789abcdef')
      if (negotiated.endsWith('.scenes')) {
        assert.ok(listener.scenes)
        const observed: string[][] = []
        const scenes = listener.scenes
        scenes.onChange(() => observed.push(scenes.titles))
        for (const title of ['First', null, 'Reopened']) {
          socket.send(
            JSON.stringify(
              title === null
                ? { kind: 'scene_removed', scene_id: 'demo' }
                : { kind: 'scene', scene_id: 'demo', title },
            ),
          )
        }
        const barrier = once(socket, 'message')
        socket.send(JSON.stringify({ kind: 'request', request_id: 'barrier' }))
        await barrier
        assert.deepEqual(observed, [['First'], [], ['Reopened']])
        assert.equal(listener.notices?.revision, 0)
      } else {
        assert.equal(listener.scenes, undefined)
      }
      if (negotiated !== 'lux.mcp-inbox') {
        const signal = Promise.withResolvers<void>()
        listener.notices?.arm(signal.resolve)
        socket.send(JSON.stringify({ kind: 'inbox', pending: true, revision: 1 }))
        await signal.promise
        assert.equal(listener.notices?.pending, true)
        const received = once(socket, 'message')
        const checkpoint = listener.checkpoint(AbortSignal.timeout(3000))
        const [request] = (await received) as [Buffer]
        assert.deepEqual(JSON.parse(request.toString()), { kind: 'renew', checkpoint: 1 })
        socket.send(JSON.stringify({ kind: 'checkpoint', revision: 1, id: 1 }))
        assert.equal(await checkpoint, 1)
      } else {
        assert.equal(listener.notices, undefined)
      }
      const refused = once(socket, 'message')
      socket.send(JSON.stringify({ kind: 'request', request_id: 'r' }))
      const [reply] = (await refused) as [Buffer]
      assert.match(reply.toString(), /"kind":"refusal"/)
      const lost = once(listener.lost, 'abort')
      socket.send(
        listener.scenes
          ? JSON.stringify({ kind: 'scene_removed', scene_id: 42 })
          : 'not valid json',
      )
      await lost
      assert.ok(!listener.notices?.pending)
      listener.close()
    },
  )
}
