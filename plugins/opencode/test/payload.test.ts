import assert from 'node:assert/strict'
import test from 'node:test'
import { payload } from '../src/payload.ts'

test('read wrapped, direct and JSON text replies without losing other fields', () => {
  const data = { clients: [] }
  for (const structuredContent of [data, { result: data }]) {
    assert.deepEqual(payload({ content: [], structuredContent }), data)
  }
  assert.deepEqual(payload({ content: [{ type: 'text', text: JSON.stringify(data) }] }), data)
  const refusal = { kind: 'error', result: data }
  assert.deepEqual(payload({ content: [], structuredContent: refusal }), refusal)
  assert.throws(() => payload({ content: [{ type: 'text', text: 'malformed' }] }))
})
