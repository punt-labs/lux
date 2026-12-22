import assert from 'node:assert/strict'
import test from 'node:test'
import type { Plugin } from '@opencode/plugin'
import { authorize } from '../src/permission.ts'

test('cancel before the permission prompt appears withdraws only this request', { timeout: 3000 }, async () => {
  const cancel = new AbortController()
  const started = Promise.withResolvers<void>()
  const prompt = Promise.withResolvers<void>()
  let queries = 0
  let metadata: unknown
  const replies: string[] = []
  const ctx = { permission: {
    assert(input: { metadata: unknown }) { metadata = input.metadata; started.resolve(); return prompt.promise },
    async list() {
      const unrelated = { id: 'other', action: 'lux', metadata: { token: 'other' } }
      return ++queries === 1 ? [unrelated] : [unrelated, { id: 'mine', action: 'lux', metadata }]
    },
    async reply(input: { requestID: string }) { replies.push(input.requestID); prompt.reject(Error('cancelled')) },
  } } as unknown as Plugin.Context
  const request = authorize(ctx, 'ses_test', 'ping', cancel.signal, false)
  await started.promise
  cancel.abort()
  await assert.rejects(request)
  assert.deepEqual(replies, ['mine'])
})

test('a previously cancelled call asks nothing; permission service failure fails closed', async () => {
  let attempted = 0
  const ctx = { permission: {
    async assert() { attempted++; throw Error('internal service failure') },
  } } as unknown as Plugin.Context
  await assert.rejects(authorize(ctx, 'ses_test', 'ping', AbortSignal.abort(), false), /aborted/i)
  assert.equal(attempted, 0)
  await assert.rejects(authorize(ctx, 'ses_test', 'ping', new AbortController().signal, false), /cannot verify/)
  assert.equal(attempted, 1)
})
