/** Preloaded only in the probe subprocess. Simulate JSON and SSE replies
 * without opening sockets. A failed DELETE must produce a cleanup warning.
 */
import assert from 'node:assert/strict'

const methods = ['initialize', 'notifications/initialized', 'tools/list', 'tools/call', 'DELETE']
/** @param {RequestInfo | URL} url @param {RequestInit} [options] */
async function fakeFetch(url, options) {
  assert.ok(options)
  assert.equal(String(url), 'http://127.0.0.1:1/mcp')
  assert.equal(options.redirect, 'error')
  const method = methods.shift()
  assert.ok(method)
  if (method !== 'initialize') {
    assert.equal(new Headers(options.headers).get('mcp-session-id'), 'private-token')
  }
  if (method === 'DELETE') {
    assert.equal(options.method, 'DELETE')
    return new Response(null, { status: 500 })
  }
  assert.equal(options.method, 'POST')
  assert.ok(typeof options.body === 'string')
  /** @type {unknown} */
  const request = JSON.parse(options.body)
  assert.ok(request && typeof request === 'object' && 'method' in request)
  assert.equal(request.method, method)
  if (method === 'initialize') {
    return Response.json({ id: 1, result: {} }, { headers: { 'mcp-session-id': 'private-token' } })
  }
  if (method === 'notifications/initialized') {
    return new Response(null, { status: 202 })
  }
  if (method === 'tools/list') {
    return new Response('data: {"id":2,"result":{"tools":[{"name":"ping"}]}}\n\n')
  }
  assert.ok('params' in request)
  assert.deepEqual(request.params, { name: 'ping', arguments: {} })
  const fault = process.env.LUX_TEST_PING_FAULT
  const result = fault
    ? { isError: true, content: [{ text: fault }] }
    : { content: [{ text: 'pong' }] }
  return Response.json({ id: 3, result })
}

// The doctor converts network errors into diagnostics. Keep test assertions
// visible even when a deliberately failed cleanup is the expected outcome.
/** @param {Parameters<typeof fakeFetch>} args */
async function checkedFetch(...args) {
  try {
    return await fakeFetch(...args)
  } catch (error) {
    process.exitCode = 1
    throw error
  }
}
globalThis.fetch = checkedFetch
