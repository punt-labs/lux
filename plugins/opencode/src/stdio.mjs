// One framing adapter per OpenCode location. The server plugin owns sessions.
import { request } from 'node:http'
import { createInterface } from 'node:readline'

const pending = new Map()
const lines = createInterface({ input: process.stdin })
lines.on('close', () => {
  for (const req of pending.values()) req.destroy()
  pending.clear()
})
lines.on('line', line => {
  let message
  try { message = JSON.parse(line) } catch { return }
  if (message?.method === 'notifications/cancelled') {
    const id = message.params?.requestId
    const req = pending.get(id)
    pending.delete(id)
    req?.destroy()
    return
  }
  if (message?.id == null || !message.method) return
  const { id } = message
  const req = request({ socketPath: process.argv[2], method: 'POST', agent: false })
  pending.set(id, req)
  function finish(result) {
    if (pending.get(id) !== req) return
    pending.delete(id)
    process.stdout.write((result || JSON.stringify({ jsonrpc: '2.0', id, error: { code: -32603,
      message: 'Lux connection interrupted. Check delivery before retrying.' } })) + '\n')
  }
  req.once('error', () => finish())
  req.once('response', res => {
    let body = ''
    res.setEncoding('utf8')
    res.on('data', chunk => { body += chunk })
    res.once('end', () => finish(res.statusCode === 200 && body))
    res.once('error', () => finish())
  })
  req.end(line)
})
