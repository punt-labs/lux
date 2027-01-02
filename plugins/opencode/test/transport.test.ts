/** Run HTTP discovery, MCP framing and socket teardown on loopback only. */
import assert from 'node:assert/strict'
import { getEventListeners, once } from 'node:events'
import { createServer, request } from 'node:http'
import { text } from 'node:stream/consumers'
import test from 'node:test'
import { WebSocketServer } from 'ws'
import { z } from 'zod'
import { serve } from '../src/bridge.ts'
import { connect, endpoint } from '../src/hub.ts'
import { Sessions } from '../src/sessions.ts'

const input = z.object({
  method: z.string(),
  id: z.number().optional(),
  params: z.object({ cursor: z.string().optional(), name: z.string().optional() }).optional(),
})

for (const [scenario, stateful, terminal, pane] of [
  ['stateless', false, '', ''],
  ['Pi', true, 't-pi', ''],
  ['tmux', true, 't-origin.1', '%42'],
  ['Lux terminal', true, 't-origin.1', ''],
  ['outside Lux', true, '', ''],
  ['malformed', true, 't-invalid\nheader', '%2\rbad'],
] as const) {
  test(`MCP handshake and origin: ${scenario}`, { timeout: 10000 }, async (t) => {
    const operations: string[] = []
    const started = Promise.withResolvers<void>()
    const cancelled = Promise.withResolvers<void>()
    let clientName: string | undefined
    const origins = new Set<unknown>()
    const senders = new Map<string, unknown>()
    const previous = process.env
    t.after(() => {
      process.env = previous
    })
    process.env = { ...previous, LUX_TERM_SESSION: terminal, TMUX_PANE: pane }
    const server = createServer((req, res) => {
      const source = [
        req.headers['x-lux-origin-terminal'] ?? '',
        req.headers['x-lux-origin-in-tmux'] ?? '',
      ]
      origins.add(source)
      if (req.method === 'DELETE') {
        operations.push('delete')
        res.writeHead(204).end()
        return
      }
      if (req.method !== 'POST') {
        res.writeHead(405).end()
        return
      }
      void text(req)
        .then((body) => {
          const message: unknown = JSON.parse(body)
          const { id, method, params } = input.parse(message)
          if (method === 'initialize') {
            const info = z.object({ clientInfo: z.object({ name: z.string() }) })
            clientName = z.object({ params: info }).parse(message).params.clientInfo.name
          }
          if (params?.name) {
            senders.set(params.name, source)
          }
          operations.push(method)
          if (method === 'notifications/cancelled') {
            cancelled.resolve()
          }
          if (params?.name === 'topic_recv') {
            started.resolve()
            return
          }
          if (id === undefined) {
            res.writeHead(202).end()
            return
          }
          if (stateful) {
            res.setHeader('mcp-session-id', 'isolated-session')
          }
          res.setHeader('Content-Type', 'application/json')
          const result =
            method === 'initialize'
              ? {
                  protocolVersion: '2025-06-18',
                  capabilities: { tools: {} },
                  serverInfo: { name: 'fixture', version: '1' },
                }
              : method === 'tools/list'
                ? {
                    tools: [
                      {
                        name: params?.cursor ? 'second' : 'first',
                        inputSchema: { type: 'object' },
                      },
                    ],
                    nextCursor: params?.cursor ? undefined : 'next',
                  }
                : { content: [{ type: 'text', text: 'pong' }] }
          res.end(JSON.stringify({ jsonrpc: '2.0', id, result }))
        })
        .catch(() => res.writeHead(400).end())
    })
    t.after(() => {
      server.closeAllConnections()
      server.close()
    })
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const address = server.address()
    assert.ok(address && typeof address !== 'string')
    const url = endpoint(`http://127.0.0.1:${address.port}/mcp`)
    if (!stateful) {
      await assert.rejects(connect(url), /requires stateful MCP/)
      return
    }
    if (scenario === 'Pi') {
      const sockets = new WebSocketServer({ server })
      t.after(() => {
        for (const socket of sockets.clients) {
          socket.terminate()
        }
        sockets.close()
      })
      sockets.on('connection', (socket, req) => {
        assert.equal(req.headers['x-lux-client-agent'], 'pi')
        socket.send(JSON.stringify({ kind: 'ready', connection_id: '0123456789abcdef' }))
      })
    }
    const hub = await connect(
      url,
      scenario === 'Pi'
        ? { kind: 'mcp-session', name: 'Pi', agent: 'pi', repo: '/fixture', host: 'localhost' }
        : undefined,
    )
    try {
      assert.equal(clientName, scenario === 'Pi' ? 'lux-pi' : 'lux-opencode')
      assert.deepEqual(
        (await hub.catalog()).tools.map((t) => t.name),
        ['first', 'second'],
      )
      const caller = new AbortController()
      assert.deepEqual((await hub.call('ping', {}, caller.signal)).content, [
        { type: 'text', text: 'pong' },
      ])
      // Closing an owner must not send cancellations for already completed calls.
      assert.deepEqual(getEventListeners(caller.signal, 'abort'), [])
      caller.abort()
      await hub.catalog()
      assert.equal(operations.includes('notifications/cancelled'), false)
      await assert.rejects(hub.call('ping', {}, AbortSignal.abort()), { name: 'AbortError' })
      if (scenario === 'Pi') {
        const controller = new AbortController()
        const waiting = hub.call('topic_recv', {}, controller.signal)
        await started.promise
        controller.abort()
        await assert.rejects(waiting, /abort/i)
        await cancelled.promise
        assert.equal(operations.filter((op) => op === 'notifications/cancelled').length, 1)
      }
      if (scenario === 'Lux terminal') {
        await Promise.all([
          hub.call('scene_show', {}, AbortSignal.timeout(3000), { terminal: 't-first', pane: '' }),
          hub.call('scene_table', {}, AbortSignal.timeout(3000), {
            terminal: 't-second',
            pane: '%2',
          }),
        ])
        assert.deepEqual(senders.get('scene_show'), ['t-first', ''])
        assert.deepEqual(senders.get('scene_table'), ['t-second', '%2'])
        origins.delete(senders.get('scene_show'))
        origins.delete(senders.get('scene_table'))
      }
    } finally {
      await hub.close()
    }
    assert.equal(
      operations.filter((op) => op === 'tools/call').length,
      scenario === 'Lux terminal' ? 3 : scenario === 'Pi' ? 2 : 1,
    )
    assert.equal(operations.at(-1), 'delete')
    const expected = scenario === 'malformed' ? ['', ''] : [terminal, pane]
    for (const source of origins) {
      assert.deepEqual(source, expected)
    }
  })
}

test('bridge recovers after failed discovery and shares the next catalog', async () => {
  let discoveries = 0
  const sessions = new Sessions({
    verify: async () => '/tmp',
    authorize: async () => undefined,
    connect: async () => {
      throw Error('unexpected connection')
    },
  })
  const bridge = await serve(sessions, async () => {
    if (++discoveries === 1) {
      throw Error('offline')
    }
    return { tools: [], instructions: 'private fixture' }
  })
  function call(method: string) {
    return new Promise<string>((resolve, reject) => {
      const req = request({ socketPath: bridge.path, method: 'POST', agent: false }, (res) => {
        if (res.statusCode !== 200) {
          res.resume()
          reject(Error(`HTTP ${res.statusCode}`))
          return
        }
        text(res).then(resolve, reject)
      })
      req.on('error', reject)
      req.end(JSON.stringify({ jsonrpc: '2.0', method, id: 1 }))
    })
  }
  try {
    await assert.rejects(call('initialize'), /HTTP 503/)
    assert.match(await call('initialize'), /private fixture/)
    assert.match(await call('tools/list'), /"tools":\[\]/)
    assert.match(await call('ping'), /"result":\{\}/)
    assert.match(await call('missing'), /Method not found/)
    assert.equal(discoveries, 2)
  } finally {
    await bridge.close()
    await sessions.close()
  }
})
