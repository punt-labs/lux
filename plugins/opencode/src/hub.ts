import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { CallToolResultSchema, type CallToolResult, type Tool } from '@modelcontextprotocol/sdk/types.js'
import { listen, type Identity } from './listener.ts'
import { version } from './version.ts'
import type { Notices } from './notices.ts'

export type Args = Record<string, unknown>
export interface Hub {
  checkpoint?(signal:AbortSignal):Promise<number>
  readonly lost?: AbortSignal
  readonly notices?: Notices
  readonly connectionID?: string
  call(name: string, args: Args, signal: AbortSignal): Promise<CallToolResult>
  close(): Promise<void>
}

export function endpoint(address = process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp'): URL {
  const url = new URL(address)
  // A supplied session_key would merge all callers into one Lux owner.
  if (url.protocol !== 'http:' || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
      url.pathname !== '/mcp' || url.search || url.hash || url.username || url.password) {
    throw Error('Lux requires a loopback HTTP /mcp endpoint without credentials or query parameters')
  }
  return url
}

export async function connect(url: URL, identity?: Identity): Promise<Hub & { catalog(): Promise<{ tools: Tool[], instructions?: string }> }> {
  const client = new Client({ name: 'lux-opencode', version })
  const listener = identity && await listen(url, identity)
  const transport = new StreamableHTTPClientTransport(listener?.mcp ?? url, {
    fetch: (input, init) => {
      const timeout = init?.method === 'DELETE' ? 3000 : 75000
      const signal = AbortSignal.timeout(timeout)
      return fetch(input, { ...init, redirect: 'error', signal: init?.method === 'GET' ? init.signal
        : init?.signal ? AbortSignal.any([init.signal, signal]) : signal })
    },
  })
  async function close(): Promise<void> {
    listener?.close()
    try { await transport.terminateSession() }
    catch { console.warn('Lux: could not confirm session cleanup; the Hub lease will expire.') }
    finally { await client.close() }
  }
  try {
    await client.connect(transport, { timeout: 10000 })
    if (!transport.sessionId) throw Error('Lux requires stateful MCP')
  } catch (error) {
    await close()
    throw error
  }
  return {
    notices: listener?.notices,
    checkpoint: listener?.checkpoint,
    lost: listener?.lost,
    connectionID: listener?.mcp.searchParams.get('session_key') ?? undefined,
    async catalog() {
      const tools: Tool[] = []
      let cursor: string | undefined
      do {
        const page = await client.listTools({ cursor }, { timeout: 10000 })
        tools.push(...page.tools)
        cursor = page.nextCursor
      } while (cursor)
      return { tools, instructions: client.getInstructions() }
    },
    async call(name, args, signal) {
      if (listener) signal = AbortSignal.any([signal, listener.lost])
      signal.throwIfAborted()
      return client.request({ method: 'tools/call', params: { name, arguments: args } },
        CallToolResultSchema, { signal, timeout: 70000 })
    },
    close,
  }
}
