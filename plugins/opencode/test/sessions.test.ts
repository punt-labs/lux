import test from 'node:test'
import assert from 'node:assert/strict'
import { dispatch } from '../src/bridge.ts'
import { endpoint, type Hub } from '../src/hub.ts'
import { Sessions, type Host } from '../src/sessions.ts'

function fixture(overrides: Partial<Host> = {}) {
  const records: string[] = []
  let count = 0
  const sessions = new Sessions({
    verify: async () => '/repo',
    authorize: async () => {},
    connect: async () => {
      const generation = ++count
      return {
        async call(name, args) {
          records.push(`${generation}:${name}`)
          if (name === 'session_identify') {
            assert.equal(args.agent, 'opencode')
            assert.equal(args.repo, '/repo')
          }
          return { content: [], structuredContent: { generation } }
        },
        async close() { records.push(`${generation}:close`) },
      }
    },
    ...overrides,
  })
  const cancel = new AbortController()
  const invoke = (id = 'ses_A', name = 'ping', args = {}) => sessions.call(id, name, args, cancel.signal)
  return { sessions, records, invoke, cancel }
}

test('two concurrent calls share one private owner; a fork has its own generation', async () => {
  const { invoke, records, sessions } = fixture()
  const ids = async (...names: string[]) => Promise.all(names.map(async name => (await invoke(name)).structuredContent?.generation))
  assert.deepEqual(await ids('ses_A', 'ses_A', 'ses_fork'), [1, 1, 2])
  await sessions.remove('ses_A')
  await sessions.remove('ses_A')
  assert.deepEqual(await ids('ses_A', 'ses_fork'), [3, 2])
  await sessions.close()
  assert.deepEqual(records.filter(line => line.endsWith('close')).sort(), ['1:close', '2:close', '3:close'])
  await assert.rejects(invoke(), /Inactive/)
})

test('reject absent metadata, argument spoofing and unknown operations before dispatch', async () => {
  const { sessions, records, cancel } = fixture()
  const catalog = { tools: [{ name: 'ping', inputSchema: { type: 'object' as const } }] }
  for (const params of [{ name: 'ping', arguments: { sessionID: 'ses_A' } },
    { name: 'ping', _meta: { 'ai.opencode/sessionID': '' } },
    { name: 'unlisted', _meta: { 'ai.opencode/sessionID': 'ses_A' } }]) {
    const result = await dispatch({ jsonrpc: '2.0', id: 1, method: 'tools/call', params }, catalog, sessions, cancel.signal)
    assert.ok('result' in result && result.result.isError)
  }
  assert.deepEqual(records, [])
})

test('a conversation archived while awaiting approval cannot revive or evict a replacement', async () => {
  const approval = Promise.withResolvers<void>()
  const started = Promise.withResolvers<void>()
  let once = true
  const { sessions, records, invoke } = fixture({ authorize: async () => {
    if (once) { once = false; started.resolve(); await approval.promise }
  } })
  const pending = invoke()
  await started.promise
  await sessions.remove('ses_A')
  await invoke()
  approval.resolve()
  await assert.rejects(pending)
  await invoke()
  assert.deepEqual(records, ['1:session_identify', '1:ping', '1:ping'])
  await sessions.close()
})

test('moving during handshake closes the stale connection without identifying it', async () => {
  const opening = Promise.withResolvers<Hub>()
  const started = Promise.withResolvers<void>()
  const { sessions, invoke } = fixture({ connect: () => { started.resolve(); return opening.promise } })
  const pending = invoke()
  await started.promise
  const removed = sessions.remove('ses_A')
  let closed = 0
  opening.resolve({ call: async () => assert.fail('stale dispatch'), close: async () => { closed++ } })
  await assert.rejects(pending)
  await removed
  assert.equal(closed, 1)
})

test('denial, foreign identities and composed frame IDs cannot reach the Hub', async () => {
  const { invoke, records } = fixture({ authorize: async (_, name) => {
    if (name === 'display_screenshot') throw Error('denied')
  } })
  await assert.rejects(invoke('ses_A', 'display_screenshot'), /denied/)
  await assert.rejects(invoke('ses_A', 'status', { repo: '/elsewhere' }))
  await assert.rejects(invoke('ses_A', 'session_identify', { agent: 'claude' }))
  await assert.rejects(invoke('ses_A', 'frame_end', { frame_id: 'sibling\x1fframe' }))
  assert.deepEqual(records, [])
})

test('deny alternate origins, redirects via query and shared session keys', () => {
  for (const url of ['https://example.org/mcp', 'http://localhost/mcp?session_key=shared', 'http://user@localhost/mcp']) {
    assert.throws(() => endpoint(url))
  }
})

test('disable requests are scoped, marker-only and terminate live sessions', async () => {
  const calls: unknown[] = []
  const { invoke } = fixture({ connect: async () => ({
    async call(name, args) { calls.push([name, args]); return { content: [{type:'text', text:'Lux repo integration: off'}] } },
    async close() { calls.push('closed') },
  }) })
  await invoke()
  await invoke('ses_A', 'enablement', { action: 'disable', integration: 'claude' })
  assert.deepEqual(calls.slice(2), [
    ['enablement', { action: 'disable', repo: '/repo', integration: 'opencode', scope: 'local' }], 'closed', 'closed',
  ])
})

test('disabling one checkout cannot revoke a sibling in another root', async () => {
  const { invoke, sessions } = fixture({ verify: async id => id === 'ses_B' ? '/linked' : '/repo',
    connect: (() => {
      let serial = 0
      return async () => {
        const generation = ++serial
        return { async call() { return { content: [{ type: 'text' as const, text: 'Lux repo integration: off' }],
          structuredContent: { generation } } }, async close() {} }
      }
    })(),
  })
  const original = await invoke('ses_B')
  await invoke('ses_A', 'enablement', { action: 'disable' })
  assert.deepEqual(await invoke('ses_B'), original)
  await sessions.close()
})

test('an unsuccessful disable leaves the existing session intact', async () => {
  const { invoke, sessions } = fixture()
  const original = await invoke()
  await invoke('ses_A', 'enablement', { action: 'disable' })
  assert.deepEqual(await invoke(), original)
  await sessions.close()
})

test('a lost connection fails the pending form, without replaying a write on recovery', async () => {
  let attempts = 0
  let closed = 0
  const { sessions, invoke } = fixture({ connect: async () => ({
    async call(name) {
      if (name === 'scene_show') { attempts++; throw Error('Lost HTTP reply') }
      return { content: [] }
    },
    async close() { closed++ },
  }) })
  await assert.rejects(invoke('ses_A', 'scene_show'), /Delivery is uncertain/)
  assert.equal(closed, 1)
  await invoke()
  await sessions.close()
  assert.equal(attempts, 1)
  assert.equal(closed, 2)
})
