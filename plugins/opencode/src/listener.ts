/** Maintain the Hub registration that ties a conversation's MCP calls to its inbox. */
import WebSocket from 'ws'
import { z } from 'zod'
import { Notices } from './notices.ts'
import { SceneIndex } from './scene-index.ts'

/** Client declaration sent in WebSocket headers and repeated during MCP identification. */
export type Identity = {
  kind: 'mcp-session'
  name: string
  friendly?: string
  host: string
  repo: string
  agent: 'opencode' | 'pi'
}

const ready = z.object({
  kind: z.literal('ready'),
  connection_id: z.string().regex(/^[0-9a-f]{16}$/),
})
const request = z.object({ kind: z.literal('request'), request_id: z.string() })
const boundary = z.strictObject({
  kind: z.literal('checkpoint'),
  id: z.int().positive(),
  revision: z.int().nonnegative(),
})

/**
 * Wait for the Hub's ownership key and return the corresponding MCP URL.
 * Only the notification protocol exposes notices. Invalid messages terminate
 * the socket; closure aborts `lost` and ends renewal. Call `close` on teardown.
 */
export async function listen(endpoint: URL, identity: Identity) {
  const url = new URL('/ws', endpoint)
  url.protocol = 'ws:'
  const headers = Object.fromEntries(
    Object.entries(identity).map(([key, value]) => [
      `X-Lux-Client-${key}`,
      encodeURIComponent(value),
    ]),
  )
  const protocol = 'lux.mcp-inbox.notify'
  const sceneProtocol = 'lux.mcp-inbox.scenes'
  const protocols = [sceneProtocol, protocol, 'lux.mcp-inbox']
  const socket = new WebSocket(url, protocols, {
    headers,
    handshakeTimeout: 8000,
    maxPayload: 1048576,
  })
  const notices = new Notices()
  const scenes = new SceneIndex()
  const notifying = () => socket.protocol === protocol || socket.protocol === sceneProtocol
  const lost = new AbortController()
  let sequence = 0
  let waiting: { id: number; resolve: (revision: number) => void } | undefined
  /** Request one revision at a time on a notifying socket. Reject after five seconds or on disconnect. */
  async function checkpoint(cancel: AbortSignal) {
    const signal = AbortSignal.any([cancel, lost.signal, AbortSignal.timeout(5000)])
    signal.throwIfAborted()
    const id = ++sequence
    const reply = Promise.withResolvers<number>()
    const abort = () => reply.reject(signal.reason)
    waiting = { id, resolve: reply.resolve }
    signal.addEventListener('abort', abort, { once: true })
    try {
      socket.send(JSON.stringify({ kind: 'renew', checkpoint: id }))
      return await reply.promise
    } finally {
      signal.removeEventListener('abort', abort)
      if (waiting?.id === id) {
        waiting = undefined
      }
    }
  }
  const opened = Promise.withResolvers<string>()
  const expired = setTimeout(() => socket.terminate(), 10000)
  socket.on('error', () => socket.terminate())
  socket.once('close', () => {
    notices.close()
    lost.abort()
    opened.reject(Error('Lux listener closed before readiness'))
  })
  // The ready frame and the initial backlog hint may arrive in one TCP read.
  // Install a single handler before awaiting readiness so neither is missed.
  let identified = false
  socket.on('message', (data) => {
    try {
      const raw = z.looseObject({ kind: z.string() }).parse(JSON.parse(data.toString()))
      if (!identified) {
        if (!protocols.includes(socket.protocol)) {
          throw Error('Unsupported Lux listener')
        }
        opened.resolve(ready.parse(raw).connection_id)
        identified = true
      } else if (
        socket.protocol === sceneProtocol &&
        (raw.kind === 'scene' || raw.kind === 'scene_removed')
      ) {
        scenes.accept(raw)
      } else if (notifying() && raw.kind === 'inbox') {
        notices.accept(raw)
      } else if (notifying() && raw.kind === 'checkpoint') {
        const mark = boundary.parse(raw)
        if (waiting?.id === mark.id) {
          waiting.resolve(mark.revision)
        }
      } else {
        // An agent is not an applet. Refuse arbitrary service requests.
        const frame = request.parse(raw)
        socket.send(
          JSON.stringify({
            kind: 'refusal',
            request_id: frame.request_id,
            code: 'rejected',
            reason: 'An agent conversation does not provide applet services.',
          }),
        )
      }
    } catch {
      opened.reject(Error('Invalid Lux listener message'))
      socket.terminate()
    }
  })
  try {
    const key = await opened.promise
    const mcp = new URL(endpoint)
    mcp.searchParams.set('session_key', key)
    // Same cadence as LuxHubClient. WebSocket pings and the HTTP GET stream
    // do not renew the Hub's independent client registration.
    const renewal = setInterval(() => {
      if (socket.readyState !== WebSocket.OPEN) {
        return
      }
      socket.send('{"kind":"renew"}', (error) => {
        if (error) {
          socket.terminate()
        }
      })
    }, 15000)
    renewal.unref()
    socket.once('close', () => clearInterval(renewal))
    return {
      mcp,
      checkpoint,
      notices: notifying() ? notices : undefined,
      scenes: socket.protocol === sceneProtocol ? scenes : undefined,
      lost: lost.signal,
      close: () => socket.terminate(),
    }
  } catch (error) {
    socket.terminate()
    throw error
  } finally {
    clearTimeout(expired)
  }
}
