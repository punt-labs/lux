/** Manage stateful HTTP connections to the local Lux Hub and their optional inbox listeners. */
import { AsyncLocalStorage } from 'node:async_hooks'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import {
  CallToolResultSchema,
  type CallToolResult,
  type Tool,
} from '@modelcontextprotocol/sdk/types.js'
import { listen, type Identity } from './listener.ts'
import { version } from './version.ts'
import type { Notices } from './notices.ts'
import { terminalOrigin, type TerminalOrigin } from './origin.ts'

/** Named tool inputs whose value types depend on the selected Hub operation. */
export type Args = Record<string, unknown>
/** One MCP session, optionally bound to a Hub-assigned listener identity. */
export interface Hub {
  readonly scenes?: import('./scene-index.ts').SceneIndex
  /** Read the Hub's inbox revision at consent time. Allow only one outstanding request. */
  checkpoint?(signal: AbortSignal): Promise<number>
  readonly lost?: AbortSignal
  readonly notices?: Notices
  readonly connectionID?: string
  /** Return tool errors as results. Cancellation or transport failure can leave delivery uncertain. */
  call(
    name: string,
    args: Args,
    signal: AbortSignal,
    origin?: TerminalOrigin,
  ): Promise<CallToolResult>
  /** Release local resources and request termination of the Hub session. */
  close(): Promise<void>
}

/** Validate a loopback HTTP `/mcp` URL. Reject credentials and caller-supplied session keys. */
export function endpoint(
  address = process.env.LUX_OPENCODE_URL ?? 'http://127.0.0.1:8430/mcp',
): URL {
  const url = new URL(address)
  // A supplied session_key would merge all callers into one Lux owner.
  if (
    url.protocol !== 'http:' ||
    !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
    url.pathname !== '/mcp' ||
    url.search ||
    url.hash ||
    url.username ||
    url.password
  ) {
    throw Error(
      'Lux requires a loopback HTTP /mcp endpoint without credentials or query parameters',
    )
  }
  return url
}

/**
 * Open a stateful session at a validated endpoint. An identity binds MCP to
 * a listener; discovery and checkout administration use independent sessions.
 * Reject a stateless handshake. Callers must close successful connections.
 */
export async function connect(
  url: URL,
  identity?: Identity,
  origin: TerminalOrigin = terminalOrigin(),
): Promise<
  Hub & {
    /** Read all tools and Hub instructions. */
    catalog(): Promise<{ tools: Tool[]; instructions?: string }>
  }
> {
  const client = new Client({ name: `lux-${identity?.agent ?? 'opencode'}`, version })
  // The SDK shares one fetch function across concurrent calls on this connection.
  const requests = new AsyncLocalStorage<TerminalOrigin>()
  const listener = identity && (await listen(url, identity))
  const transport = new StreamableHTTPClientTransport(listener?.mcp ?? url, {
    fetch: (input, init) => {
      const timeout = init?.method === 'DELETE' ? 3000 : 75000
      const signal = AbortSignal.timeout(timeout)
      const headers = new Headers(init?.headers)
      const { terminal, pane } = requests.getStore() ?? origin
      headers.set('X-Lux-Origin-Terminal', terminal)
      headers.set('X-Lux-Origin-In-Tmux', pane)
      return fetch(input, {
        ...init,
        headers,
        redirect: 'error',
        signal:
          init?.method === 'GET'
            ? init.signal
            : init?.signal
              ? AbortSignal.any([init.signal, signal])
              : signal,
      })
    },
  })
  async function close(): Promise<void> {
    listener?.close()
    try {
      await transport.terminateSession()
    } catch {
      console.warn('Lux: could not confirm session cleanup; the Hub lease will expire.')
    } finally {
      await client.close()
    }
  }
  try {
    await client.connect(transport, { timeout: 10000 })
    if (!transport.sessionId) {
      throw Error('Lux requires stateful MCP')
    }
  } catch (error) {
    await close()
    throw error
  }
  return {
    notices: listener?.notices,
    scenes: listener?.scenes,
    checkpoint: listener?.checkpoint,
    lost: listener?.lost,
    connectionID: listener?.mcp.searchParams.get('session_key') ?? undefined,
    /** Collect every page of tools and the instructions from initialization. */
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
    /** Cancel the request if its listener loses ownership, even if HTTP remains available. */
    async call(name, args, signal, source = origin) {
      if (listener) {
        signal = AbortSignal.any([signal, listener.lost])
      }
      signal.throwIfAborted()
      // The SDK retains its abort listener after a response. Forward cancellation
      // only while the request is outstanding, never during later session teardown.
      const request = new AbortController()
      const abort = () => request.abort(signal.reason)
      signal.addEventListener('abort', abort, { once: true })
      try {
        return await requests.run(source, () =>
          client.request(
            { method: 'tools/call', params: { name, arguments: args } },
            CallToolResultSchema,
            { signal: request.signal, timeout: 70000 },
          ),
        )
      } finally {
        signal.removeEventListener('abort', abort)
      }
    },
    close,
  }
}
