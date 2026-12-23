import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import type { Plugin } from '@opencode/plugin'
import type { Sessions } from '../src/sessions.ts'
import { delivery } from '../src/wake.ts'

function rig() {
  const consent = new AbortController()
  const state = {
    revision: 1,
    depth: 1,
    allowed: true,
    busy: false,
    forms: 0,
    prompts: 0,
    interrupted: false,
    submitted: 0,
    reads: 0,
    lostReply: false,
    prompt: '',
    moved: false,
  }
  const ctx = {
    location: { directory: '/repo', project: { id: 'first' } },
    permission: { list: async () => Array.from({ length: state.prompts }) },
    session: {
      form: { list: async () => Array.from({ length: state.forms }) },
      get: async () => ({
        id: 'ses_A',
        projectID: state.moved && state.reads ? 'second' : 'first',
        location: { directory: '/repo' },
        time: { busy: state.busy ? 3 : 1, idle: 2 },
        outcome: state.interrupted ? 'interrupted' : 'succeeded',
      }),
      synthetic: async ({ text }: { text: string }) => {
        state.submitted++
        state.prompt = text
        if (state.lostReply) {
          throw Error('uncertain')
        }
      },
    },
  } as unknown as Plugin.Context
  const sessions = {
    connection: () => 'owner',
    grant: () => ({ signal: consent.signal, revision: state.revision }),
    authorizeWake: async () => {
      if (!state.allowed) {
        throw Error('denied')
      }
    },
    call: async () => {
      state.reads++
      return {
        content: [],
        structuredContent: {
          clients: [
            { connection_id: 'owner', inbox_depth: state.depth },
            { connection_id: 'peer', inbox_depth: 1 },
          ],
        },
      }
    },
  } as unknown as Sessions
  const notify = delivery(ctx, sessions)
  return { state, consent, notify: () => notify('ses_A') }
}

for (const condition of [
  'busy',
  'forms',
  'prompts',
  'interrupted',
  'denied',
  'empty',
  'revoked',
  'drained',
  'moved',
]) {
  test(`no wake while ${condition}`, async () => {
    const { state, consent, notify } = rig()
    if (condition === 'busy') {
      state.busy = true
    }
    if (condition === 'moved') {
      state.moved = true
    }
    if (condition === 'forms') {
      state.forms = 1
    }
    if (condition === 'prompts') {
      state.prompts = 1
    }
    if (condition === 'interrupted') {
      state.interrupted = true
    }
    if (condition === 'denied') {
      state.allowed = false
    }
    if (condition === 'empty') {
      state.depth = 0
    }
    notify()
    if (condition === 'revoked') {
      consent.abort()
    }
    if (condition === 'drained') {
      state.revision = 0
      notify()
    }
    await delay(180)
    consent.abort()
    assert.equal(state.submitted, 0)
    assert.equal(state.reads, condition === 'empty' || condition === 'moved' ? 1 : 0)
  })
}

test('one attempt per burst, including an uncertain submission', async () => {
  const { state, consent, notify } = rig()
  state.lostReply = true
  for (let i = 0; i < 100; i++) {
    notify()
  }
  await delay(180)
  notify()
  await delay(180)
  assert.equal(state.submitted, 1)
  assert.match(state.prompt, /up to 32/)
  state.revision = 3
  notify()
  await delay(180)
  consent.abort()
  assert.equal(state.submitted, 2)
})
