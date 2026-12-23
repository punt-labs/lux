import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'

/**
 * Read the two FastMCP reply formats. Unwrap only a sole `result` field so
 * error envelopes stay intact. Callers validate the operation-specific shape.
 * Malformed JSON fails at the boundary instead of becoming an empty listing.
 */
export function payload(reply: CallToolResult): unknown {
  const first = reply.content[0]
  const raw: unknown =
    reply.structuredContent ?? (first?.type === 'text' ? JSON.parse(first.text) : undefined)
  if (raw && typeof raw === 'object' && 'result' in raw && Object.keys(raw).length === 1) {
    return raw.result
  }
  return raw
}
