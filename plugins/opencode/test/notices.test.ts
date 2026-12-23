import assert from 'node:assert/strict'
import test from 'node:test'
import { Notices } from '../src/notices.ts'

test('an early hint survives arming, repeats are inert, and close retires the revision', () => {
  const notices = new Notices()
  const seen: boolean[] = []
  const first = { kind: 'inbox', revision: 1, pending: true }
  notices.accept(first)
  notices.arm(() => seen.push(notices.pending))
  notices.accept(first)
  notices.accept({ ...first, revision: 2, pending: false })
  notices.accept(first)
  notices.accept({ ...first, revision: 5 })
  notices.close()
  notices.accept({ ...first, revision: 6 })
  assert.deepEqual(seen, [true, false, true, false])
  assert.equal(notices.pending, false)
})

test('a notice cannot carry instructions or a topic', () => {
  const notices = new Notices()
  for (const extra of [
    { topic: 'private' },
    { payload: { answer: 1 } },
    { revision: 0 },
    { pending: 'yes' },
  ]) {
    assert.throws(() => notices.accept({ kind: 'inbox', revision: 1, pending: true, ...extra }))
  }
  assert.equal(notices.pending, false)
})
