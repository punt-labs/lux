import assert from 'node:assert/strict'
import { text } from 'node:stream/consumers'
import { z } from 'zod'

/**
 * Read a complete UTF-8 request before the provider validates its own protocol.
 * @param {import('node:http').IncomingMessage} request
 * @returns {Promise<unknown>}
 */
export async function requestBody(request) {
  /** @type {unknown} */
  const body = JSON.parse(await text(request))
  return body
}

/**
 * Resolve the ephemeral TCP port only after the listening event.
 * @param {import('node:http').Server} server
 */
export function providerURL(server) {
  const address = server.address()
  assert.ok(address && typeof address !== 'string', 'Expected a listening TCP provider')
  return `http://127.0.0.1:${address.port}`
}

const envelope = z.object({ result: z.json().optional() })

/**
 * Unwrap Code Mode results. Preserve raw text and unwrapped scene JSON verbatim.
 * @param {string} output
 * @returns {string}
 */
export function toolOutput(output) {
  if (!output.startsWith('{')) {
    return output
  }
  const { result } = envelope.parse(JSON.parse(output))
  if (result === undefined) {
    return output
  }
  return typeof result === 'string' ? result : JSON.stringify(result)
}
