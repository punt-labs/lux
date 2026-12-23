/** Serve the stdio adapter over a private Unix socket so OpenCode retains control of permissions. */
import { mkdtemp, rm } from 'node:fs/promises'
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { z } from 'zod'
import type { Tool } from '@modelcontextprotocol/sdk/types.js'
import { Refusal, type Sessions } from './sessions.ts'
import { version } from './version.ts'

const request = z.object({
  jsonrpc: z.literal('2.0'),
  id: z.union([z.string(), z.number()]),
  method: z.string(),
  params: z.unknown().optional(),
})
const call = z.object({
  _meta: z.object({ 'ai.opencode/sessionID': z.string().regex(/^ses_[\w-]{1,124}$/) }),
  name: z.string(),
  arguments: z.record(z.string(), z.unknown()).default({}),
})
/** Hub discovery data shared by clients without sharing a conversation's connection. */
export type Catalog = { tools: Tool[]; instructions?: string }

/**
 * Answer discovery locally and route listed tools by OpenCode's session metadata.
 * Invalid envelopes reject; unknown methods return JSON-RPC errors. Tool failures
 * become MCP error results with only deliberate refusal messages exposed.
 */
export async function dispatch(
  raw: unknown,
  catalog: Catalog,
  sessions: Sessions,
  signal: AbortSignal,
) {
  const { id, method, params } = request.parse(raw)
  const reply = { jsonrpc: '2.0', id }
  switch (method) {
    case 'initialize':
      return {
        ...reply,
        result: {
          protocolVersion: '2025-06-18',
          capabilities: { tools: {} },
          serverInfo: { name: 'lux', version },
          instructions: catalog.instructions,
        },
      }
    case 'ping':
      return { ...reply, result: {} }
    case 'tools/list':
      return { ...reply, result: { tools: catalog.tools } }
    case 'tools/call': {
      try {
        const parsed = call.safeParse(params)
        if (!parsed.success) {
          throw new Refusal('Lux requires OpenCode conversation metadata and valid arguments.')
        }
        const { name, arguments: args, _meta } = parsed.data
        if (!catalog.tools.some((tool) => tool.name === name)) {
          throw new Refusal('Unknown Lux tool.')
        }
        const result = await sessions.call(_meta['ai.opencode/sessionID'], name, args, signal)
        return { ...reply, result }
      } catch (error) {
        const text =
          error instanceof Refusal
            ? error.message
            : 'Lux request interrupted or unavailable. Check state before retrying.'
        return { ...reply, result: { isError: true, content: [{ type: 'text', text }] } }
      }
    }
    default:
      return { ...reply, error: { code: -32601, message: 'Method not found' } }
  }
}

/**
 * Start the bridge and return its socket path and cleanup function. Requests
 * share lazy discovery until it fails, then the next request retries discovery.
 * Closing the response cancels dispatch. The caller owns session cleanup.
 */
export async function serve(sessions: Sessions, discover: () => Promise<Catalog>) {
  const directory = await mkdtemp(join(tmpdir(), 'lux-oc-'))
  const path = join(directory, 'mcp')
  let catalog: Promise<Catalog> | undefined
  async function handle(req: IncomingMessage, res: ServerResponse) {
    const cancel = new AbortController()
    res.once('close', () => cancel.abort())
    const chunks: Buffer[] = []
    let size = 0
    for await (const chunk of req) {
      if (!Buffer.isBuffer(chunk)) {
        throw Error('Expected binary MCP request')
      }
      size += chunk.length
      if (size > 32 * 1024 * 1024) {
        return res.writeHead(413).end()
      }
      chunks.push(chunk)
    }
    const raw: unknown = JSON.parse(Buffer.concat(chunks).toString())
    catalog ??= discover().catch((error) => {
      catalog = undefined
      throw error
    })
    const result = await dispatch(raw, await catalog, sessions, cancel.signal)
    res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(result))
  }
  const server = createServer((req, res) => {
    void handle(req, res).catch(() => {
      if (res.headersSent || res.destroyed) {
        res.destroy()
        return
      }
      res.writeHead(503).end()
    })
  })
  server.setTimeout(120000, (socket) => socket.destroy())
  async function close() {
    server.close()
    server.closeAllConnections()
    await rm(directory, { recursive: true, force: true })
  }
  try {
    await new Promise<void>((resolve, reject) => {
      server.once('error', reject)
      server.listen(path, resolve)
    })
    return { path, close }
  } catch (error) {
    await close()
    throw error
  }
}
