import WebSocket from 'ws'
import { z } from 'zod'
import { Notices } from './notices.ts'

export type Identity = { kind: 'mcp-session', name: string, host: string, repo: string, agent: 'opencode' }

const ready = z.object({ kind: z.literal('ready'), connection_id: z.string().regex(/^[0-9a-f]{16}$/) })
const request = z.object({ kind: z.literal('request'), request_id: z.string() })

// The Hub supplies the same ownership key it uses for an SDK listener.
// Never accept a session_key supplied by the model or by a configuration URL.
export async function listen(endpoint: URL, identity: Identity) {
  const url = new URL('/ws', endpoint)
  url.protocol = 'ws:'
  const headers = Object.fromEntries(Object.entries(identity).map(([key, value]) =>
    [`X-Lux-Client-${key}`, encodeURIComponent(value)]))
  const protocol = 'lux.mcp-inbox.notify'
  const socket = new WebSocket(url, [protocol, 'lux.mcp-inbox'], { headers, handshakeTimeout: 8000, maxPayload: 1048576 })
  const notices = new Notices()
  const lost = new AbortController()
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
  socket.on('message', data => {
    try {
      const raw = JSON.parse(data.toString())
      if (!identified) {
        if (![protocol, 'lux.mcp-inbox'].includes(socket.protocol)) throw Error('Unsupported Lux listener')
        opened.resolve(ready.parse(raw).connection_id)
        identified = true
      } else if (socket.protocol === protocol && raw.kind === 'inbox') {
        notices.accept(raw)
      } else {
        // An agent is not an applet. Refuse arbitrary service requests.
        const frame = request.parse(raw)
        socket.send(JSON.stringify({ kind: 'refusal', request_id: frame.request_id,
          code: 'rejected', reason: 'An OpenCode conversation does not provide applet services.' }))
      }
    } catch { opened.reject(Error('Invalid Lux listener message')); socket.terminate() }
  })
  try {
    const key = await opened.promise
    const mcp = new URL(endpoint)
    mcp.searchParams.set('session_key', key)
    // Same cadence as LuxHubClient. WebSocket pings and the HTTP GET stream
    // do not renew the Hub's independent client registration.
    const renewal = setInterval(() => {
      if (socket.readyState !== WebSocket.OPEN) return
      socket.send('{"kind":"renew"}', error => { if (error) socket.terminate() })
    }, 15000)
    renewal.unref()
    socket.once('close', () => clearInterval(renewal))
    return { mcp, notices: socket.protocol === protocol ? notices : undefined, lost: lost.signal, close: () => socket.terminate() }
  } catch (error) {
    socket.terminate()
    throw error
  } finally { clearTimeout(expired) }
}
