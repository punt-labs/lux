import assert from 'node:assert/strict'
import { headers } from './room.mjs'
import { pathToFileURL } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { CallToolResultSchema, ListRootsRequestSchema } from '@modelcontextprotocol/sdk/types.js'

/**
 * A control owns one identified MCP session. Await each call before the next
 * so the scripted Claude provider can associate each result with its request.
 * @typedef {object} Control
 * @property {(name: string, args?: import('../../src/hub.ts').Args) => Promise<string>} call
 */

/**
 * Advertise the checkout on one stateful HTTP transport without starting a CLI.
 * Terminate the MCP session before closing the client, even if the probe fails.
 * @param {string} url Private Hub MCP endpoint.
 * @param {string} cwd Checkout advertised as the client's root.
 * @param {(control: Control) => Promise<void>} run
 */
export async function withControl(url, cwd, run) {
  const client = new Client(
    { name: 'claude-code', version: 'test' },
    { capabilities: { roots: {} } },
  )
  client.setRequestHandler(ListRootsRequestSchema, () => ({
    roots: [{ uri: pathToFileURL(cwd).href }],
  }))
  const transport = new StreamableHTTPClientTransport(new URL(url), { requestInit: { headers } })
  /** @type {Control['call']} */
  const call = async (name, args = {}) => {
    const result = CallToolResultSchema.parse(await client.callTool({ name, arguments: args }))
    assert.ok(!result.isError, `${name} failed on the control`)
    return result.content
      .filter((block) => block.type === 'text')
      .map((block) => block.text)
      .join('')
  }
  try {
    await client.connect(transport)
    assert.match(
      await call('session_identify', { kind: 'mcp-session', name: 'Claude', repo: cwd }),
      /identified:/,
    )
    await run({ call })
  } finally {
    try {
      await transport.terminateSession()
    } finally {
      await client.close()
    }
  }
}
