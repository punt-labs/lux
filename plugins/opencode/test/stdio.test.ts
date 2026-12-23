import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { createServer } from 'node:http'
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
  server.on('request', async (req, res) => {
    let body = ''
    for await (const data of req) body += data
    const { id } = rpc.parse(JSON.parse(body))
    if (id === 1) {
      res.once('close', () => cancelled.resolve())
      received.resolve()
    } else res.end(JSON.stringify({ id, result: {} }))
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
  child.stdin.write('{"method":"ping","id":2}\n')
  await output
  const exit = once(child, 'exit')
  child.stdin.end()
  await exit
  assert.deepEqual(
    stdout
      .trim()
      .split('\n')
      .map((line) => rpc.parse(JSON.parse(line)).id),
    [2],
  )
})
