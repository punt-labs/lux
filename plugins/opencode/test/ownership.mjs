// Point this only at a disposable Hub. Exercise the real stateful HTTP endpoint.
import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { CallToolResultSchema } from '@modelcontextprotocol/sdk/types.js'

assert.ok(process.env.LUX_OPENCODE_URL, 'Use a private demo Hub')
const endpoint = new URL(process.env.LUX_OPENCODE_URL)
assert.equal(endpoint.hostname, '127.0.0.1')
assert.notEqual(endpoint.port, '8430')
const topic = `probe.${randomUUID()}`
const controller = new AbortController()
const signal = controller.signal
const A = 'ses_probeAlpha'
const B = 'ses_probeBeta'

// Negative control: both conversation IDs use the same MCP connection.
async function shared() {
  const client = new Client({ name: 'opencode', version: '2.6.4' })
  const transport = new StreamableHTTPClientTransport(endpoint)
  await client.connect(transport)
  return {
    /** @param {string} id @param {string} name @param {import('../src/hub.ts').Args} args */
    async call(id, name, args) {
      return CallToolResultSchema.parse(
        await client.callTool({ name, arguments: args, _meta: { 'ai.opencode/sessionID': id } }),
      )
    },
    close: async () => {
      await transport.terminateSession()
      await client.close()
    },
  }
}

async function native() {
  const { Sessions } = await import('../src/sessions.ts')
  const { connect } = await import('../src/hub.ts')
  const { execFileSync } = await import('node:child_process')
  const repo = execFileSync(executable('git'), ['rev-parse', '--show-toplevel'], {
    encoding: 'utf8',
  }).trim()
  return new Sessions({
    verify: async () => repo,
    authorize: async () => {},
    connect: (identity) => connect(endpoint, identity),
  })
}

const sessions = process.argv.includes('--shared') ? await shared() : await native()
/** @param {string} id @param {string} name @param {import('../src/hub.ts').Args} [args] */
async function invoke(id, name, args = {}) {
  const result = await sessions.call(id, name, args, signal)
  assert(!result.isError, JSON.stringify(result.content))
  const block = result.content[0]
  assert.ok(block?.type === 'text', `Expected text from ${name}`)
  const text = block.text
  console.log(id, name, text)
  return text
}
try {
  await Promise.all([
    invoke(A, 'topic_subscribe', { topic }),
    invoke(B, 'topic_subscribe', { topic: `${topic}.other` }),
  ])
  await invoke(A, 'topic_publish', { topic, payload: { owner: 'alpha' } })
  const foreign = await invoke(B, 'topic_recv')
  const owner = await invoke(A, 'topic_recv')
  assert.equal(foreign, 'none', 'B consumed an event belonging to A')
  assert.match(owner, /alpha/)
} finally {
  await sessions.close()
}
