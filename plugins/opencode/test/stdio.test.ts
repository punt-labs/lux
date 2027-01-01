import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { createServer } from 'node:http'
import { text } from 'node:stream/consumers'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { z } from 'zod'

const rpc = z.object({ id: z.number() })

test('a cancelled request has no late JSON-RPC response', { timeout: 8000 }, async (t) => {
  const dir = await mkdtemp('/tmp/lux-stdio-')
  const socket = join(dir, 'rpc')
  const server = createServer()
  const cancelled = Promise.withResolvers<void>()
  const received = Promise.withResolvers<void>()
  const pendingAtEOF = Promise.withResolvers<void>()
  const disconnected = Promise.withResolvers<void>()
  server.on('request', (req, res) => {
    void text(req)
      .then((body) => {
        const { id } = rpc.parse(JSON.parse(body))
        if (id === 1) {
          res.once('close', () => cancelled.resolve())
          received.resolve()
        } else if (id === 3) {
          res.writeHead(503).end('private diagnostic')
        } else if (id === 4) {
          // Keep this request outstanding until the adapter observes EOF.
          res.once('close', () => disconnected.resolve())
          pendingAtEOF.resolve()
        } else {
          res.end(JSON.stringify({ id, result: {} }))
        }
      })
      .catch((error) => {
        res.destroy()
        received.reject(error)
      })
  })
  server.listen(socket)
  await once(server, 'listening')
  const child = spawn(process.execPath, [
    fileURLToPath(new URL('../src/stdio.mjs', import.meta.url)),
    socket,
  ])
  t.after(async () => {
    child.kill()
    server.close()
    server.closeAllConnections()
    await rm(dir, { recursive: true, force: true })
  })
  let stdout = ''
  child.stdout.on('data', (data) => {
    stdout += data
  })
  child.stdin.write('{"method":"tools/call","id":1}\n')
  await received.promise
  child.stdin.write('{"method":"notifications/cancelled","params":{"requestId":1}}\n')
  await cancelled.promise
  const output = once(child.stdout, 'data')
  child.stdin.write('malformed\n{"method":"notifications/cancelled"}\n{"method":"notification"}\n')
  child.stdin.write('{"method":"ping","id":2}\n')
  await output
  const refused = once(child.stdout, 'data')
  child.stdin.write('{"method":"ping","id":3}\n')
  await refused
  assert.doesNotMatch(stdout, /private diagnostic/)
  assert.match(stdout, /Lux connection interrupted/)
  const closed = once(child, 'close')
  child.stdin.write('{"method":"ping","id":4}\n')
  await pendingAtEOF.promise
  child.stdin.end()
  await closed
  assert.equal(child.exitCode, 0)
  assert.equal(child.signalCode, null)
  await disconnected.promise
  assert.deepEqual(
    stdout
      .trim()
      .split('\n')
      .map((line) => rpc.parse(JSON.parse(line)).id),
    [2, 3],
  )
})
