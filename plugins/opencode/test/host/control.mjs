import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { ListRootsRequestSchema } from '@modelcontextprotocol/sdk/types.js'

// Claude-style control: one stateful HTTP transport advertising its checkout.
// This exercises the MCP contract without running Claude or using credentials.
export async function withControl(url, cwd, run) {
  const client = new Client({ name: 'claude-code', version: 'test' }, { capabilities: { roots: {} } })
  client.setRequestHandler(ListRootsRequestSchema, () => ({ roots: [{ uri: pathToFileURL(cwd).href }] }))
  const transport = new StreamableHTTPClientTransport(new URL(url))
  async function call(name, args = {}) {
    const result = await client.callTool({ name, arguments: args })
    assert.ok(!result.isError, `${name} failed on the control`)
    return result.content.map(block => block.text).join('')
  }
  try {
    await client.connect(transport)
    assert.match(await call('session_identify', { kind: 'mcp-session', name: 'Claude', repo: cwd }), /identified:/)
    await run({ call })
  } finally {
    try { await transport.terminateSession() } finally { await client.close() }
  }
}
