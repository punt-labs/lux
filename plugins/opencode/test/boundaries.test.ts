import assert from 'node:assert/strict'
import test from 'node:test'
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Plugin } from '@opencode/plugin/tui'
import { parse, usage } from '../src/arguments.ts'
import { present, registerActivityUI } from '../src/presentation.ts'
import { activityMessage, formatResult, registerActivity } from '../src/results.ts'
import { SceneIndex } from '../src/scene-index.ts'

const reply = (text: string): CallToolResult => ({ content: [{ type: 'text', text }] })

test('invalid identifiers, options and extra operands expose only command usage', () => {
  for (const [verb, input] of [
    ['scene-clear', '"   "'],
    ['scene-clear', '"private\\u001fscene"'],
    ['frame-remove', 'private second'],
    ['scene-show', 'private [] ]'],
    ['scene-show', 'private [] frame_id=""'],
    ['scene-show', 'private [] frame_flags={"auto_resize":1}'],
    ['scene-show', 'private [] frame_ttl_seconds=0'],
    ['scene-show', 'private [] title="unterminated'],
    ['scene-inspect', 'private want-geometry=true'],
    ['scene-ls', 'want_visibility="false"'],
    ['topic-publish', 'private {} more'],
    ['session-identify', 'cli private agent='],
    ['event-ls', '9007199254740992'],
  ] as const) {
    assert.throws(() => parse(verb, input), { message: `Invalid arguments. Usage: ${usage(verb)}` })
  }
})

test('omitted arguments stay absent and a zero receive timeout remains explicit', () => {
  for (const verb of ['display-info', 'event-ls', 'error-ls', 'topic-recv'] as const) {
    assert.deepEqual(parse(verb, '  '), {})
  }
  assert.deepEqual(parse('status', '"/tmp/my repo"'), { repo: '/tmp/my repo' })
  assert.deepEqual(parse('topic-publish', 'build'), { topic: 'build' })
  assert.deepEqual(parse('topic-recv', 'timeout_seconds=0'), { timeout_seconds: 0 })
  assert.deepEqual(parse('topic-recv', '60.0'), { timeout_seconds: 60 })
  for (const input of ['-1', '1e1', '60.01', 'timeout_seconds=', 'timeout_seconds=NaN']) {
    assert.throws(
      () => parse('topic-recv', input),
      /Usage: \/lux\/topic-recv \[timeout_seconds=0\.\.60\]/,
    )
  }
})

test('object envelopes override text; string envelopes defer to the actual text blocks', async () => {
  const wrapped = { result: { scenes: ['private'] } }
  const result = await formatResult('scene_ls', {
    ...reply('{truncated'),
    structuredContent: wrapped,
  })
  assert.equal(result.error, false)
  assert.equal(result.text, JSON.stringify(wrapped.result, null, 2))
  assert.doesNotMatch(result.summary + result.history, /private/)
  const empty = await formatResult('topic_recv', {
    ...reply('none'),
    structuredContent: { result: 'private' },
  })
  assert.equal(empty.text, 'No events.')
  assert.doesNotMatch(JSON.stringify(empty), /private/)
  const malformed = await formatResult('scene_ls', {
    ...reply('["private"'),
    structuredContent: { result: 'ignored' },
  })
  assert.equal(malformed.error, true)
  assert.equal(malformed.text, 'Malformed Lux response.')
  assert.doesNotMatch(JSON.stringify(malformed), /private/)
})

test('structured errors preserve sanitized details only in the terminal', async () => {
  for (const reason of [undefined, null, '\x1b[31mprivate\x1b[0m\u202e']) {
    const error = reason === undefined ? { kind: 'error' } : { kind: 'error', reason }
    const result = await formatResult('scene_show', {
      ...reply('private'),
      structuredContent: { result: error },
    })
    assert.deepEqual(result, {
      error: true,
      text: 'private',
      summary: 'scene show failed',
      history: 'scene show failed',
    })
  }
  const invalid = await formatResult('private', {
    content: [],
    structuredContent: { result: { count: 1n } },
  })
  assert.equal(invalid.text, 'Malformed Lux response.')
  assert.equal(invalid.history, 'Lux request failed')
})

test('only one PNG and its size line count as a capture', async () => {
  const picture = { type: 'image' as const, mimeType: 'image/png', data: 'private' }
  for (const input of [
    reply('/remote/private/screenshots/lux-screenshot-123abc_d.png'),
    { content: [picture] },
    { content: [{ ...picture, mimeType: 'image/jpeg' }, ...reply('Lux, 2 x 1').content] },
    { content: [picture, ...reply('Lux, 2 x 1').content, ...reply('extra').content] },
  ]) {
    const result = await formatResult('display_screenshot', input)
    assert.equal(result.error, true)
    assert.match(result.text, /^Invalid capture reply\./)
    assert.equal(result.preview, undefined)
    assert.doesNotMatch(JSON.stringify(result), /private/)
  }
})

test('confirmation text must match the whole bounded receipt to enter history', async () => {
  for (const [name, text] of [
    ['topic_publish', 'delivered:12345678901'],
    ['ping', 'pong rtt=0.001s private'],
  ] as const) {
    const result = await formatResult(name, reply(text))
    assert.equal(result.text, text)
    assert.ok(!result.history.includes(text))
    assert.ok(!result.summary.includes(text))
  }
  assert.equal(
    (await formatResult('topic_subscribe', reply('subscribed:private'))).text,
    'Subscribed.',
  )
  assert.equal(
    (await formatResult('topic_unsubscribe', reply('unsubscribed:private'))).text,
    'Unsubscribed.',
  )
  assert.equal((await formatResult('scene_clear_all', reply('cleared'))).text, 'Scene cleared.')
})

async function activityHook() {
  let after!: (event: unknown) => void
  await registerActivity({
    tool: {
      hook(_name: string, handler: typeof after) {
        after = handler
      },
    },
  } as unknown as Parameters<typeof registerActivity>[0])
  return after
}

test('structured errors override apparent acceptance in a text block', async () => {
  const after = await activityHook()
  const event = {
    tool: 'lux.scene_show',
    status: 'completed',
    result: {
      content: [{ type: 'image' }, { type: 'text', text: 'shown:private' }],
      output: { kind: 'error', reason: 'private' },
      metadata: {},
    },
  }
  after(event)
  const metadata = event.result.metadata
  assert.ok('luxActivity' in metadata)
  assert.deepEqual(activityMessage(metadata.luxActivity), {
    message: 'scene show failed. See tool details.',
    error: true,
  })
})

test('activity ignores unfinished calls and counts only distinct known nested tools', async () => {
  const after = await activityHook()
  const toolCalls = [
    null,
    {},
    { tool: 42 },
    { tool: 'lux.private' },
    { tool: 'lux.ping' },
    { tool: 'lux_ping' },
    { tool: 'lux.scene_ls' },
  ]
  const event = {
    tool: 'execute',
    status: 'pending',
    result: { content: [], metadata: { toolCalls } },
  }
  after(event)
  assert.deepEqual(event.result.metadata, { toolCalls })
  event.status = 'completed'
  after(event)
  const metadata = event.result.metadata
  assert.ok('luxActivity' in metadata)
  assert.deepEqual(activityMessage(metadata.luxActivity), {
    message: 'Code Mode called ping + 1 more',
    error: false,
  })
  for (const invalid of [null, 'ping', {}, { name: 42 }, { name: 'private' }]) {
    assert.equal(activityMessage(invalid), undefined)
  }
  assert.deepEqual(activityMessage({ name: 'ping' }), { message: 'ping completed', error: false })
})

function terminal() {
  const pages: string[] = []
  const notices: { message: string; variant: string }[] = []
  const listeners = new Map<string, (event: unknown) => void>()
  const route = { type: 'session', sessionID: 'here' }
  const ctx = {
    renderer: { width: 22, height: 11 },
    data: {
      on(name: string, handler: (event: unknown) => void) {
        listeners.set(name, handler)
        return () => listeners.delete(name)
      },
    },
    ui: {
      router: { current: () => route },
      toast: {
        show: ({ message, variant }: { message: string; variant: string }) =>
          notices.push({ message, variant }),
      },
      dialog: {
        confirm: async ({ message }: { message: string }) => {
          pages.push(message)
          return false
        },
        alert: async ({ message }: { message: string }) => {
          pages.push(message)
        },
      },
    },
  } as unknown as Plugin.Context
  function emit(type: string, data: Record<string, unknown>) {
    const listener = listeners.get(`session.tool.${type}`)
    assert.ok(listener)
    listener({ data })
  }
  return { ctx, pages, notices, route, emit }
}

test('a short inspection stays in a dialog instead of exposing its contents in a toast', async () => {
  const { ctx, pages, notices } = terminal()
  await present(ctx, await formatResult('scene_inspect', reply('private')), 'here')
  assert.deepEqual(pages, ['private'])
  assert.deepEqual(notices, [])
})

test('closing a one-row dialog stops pagination at a complete grapheme', async () => {
  const { ctx, pages, notices } = terminal()
  await present(ctx, await formatResult('scene_inspect', reply('123456👩‍💻end\nprivate')), 'here')
  assert.deepEqual(pages, ['123456👩‍💻'])
  assert.deepEqual(notices, [])
})

test('status toasts omit long preference values and private diagnostic paths', async () => {
  const { ctx, notices } = terminal()
  for (const detail of [
    'Lux display preference: ' + 'a'.repeat(25),
    'Display preference unavailable: /private',
  ]) {
    await present(
      ctx,
      await formatResult('status', reply(`integration: enabled\n${detail}`)),
      'here',
    )
  }
  assert.deepEqual(notices, [
    { message: 'integration: enabled', variant: 'info' },
    { message: 'integration: enabled\nDisplay preference unavailable', variant: 'info' },
  ])
})

test('activity retains only the last 128 pending Lux calls and consumes completions once', () => {
  const { ctx, notices, emit, route } = terminal()
  const dispose = registerActivityUI(ctx)
  const call = (id: number) => ({ id: String(id), sessionID: 'here', assistantMessageID: 'msg' })
  for (let id = 0; id <= 128; id++) {
    emit('input.started', { ...call(id), name: 'lux.ping' })
  }
  emit('input.started', { ...call(129), name: 'other' })
  emit('input.started', { ...call(130), name: 'lux.ping', sessionID: 'away' })
  emit('failed', call(0))
  emit('failed', call(129))
  assert.deepEqual(notices, [])
  emit('failed', call(1))
  emit('failed', call(1))
  route.sessionID = 'away'
  emit('failed', { ...call(130), sessionID: 'away' })
  emit('failed', call(2))
  route.sessionID = 'here'
  emit('failed', call(2))
  emit('success', { ...call(128), metadata: { luxActivity: { name: 'scene_show', failed: true } } })
  emit('failed', call(128))
  assert.deepEqual(notices, [
    { message: 'ping failed. See tool details.', variant: 'error' },
    { message: 'scene show failed. See tool details.', variant: 'error' },
  ])
  dispose()
})

test('bad listings and failed mutations leave titles and the listing version intact', () => {
  const index = new SceneIndex()
  const args = { scene_id: 'report', frame_id: 'frame', title: 'Report' }
  index.apply('scene_show', args, reply('shown:report'), 'owner', 0)
  const before = index.version
  for (const [name, result] of [
    ['scene_ls', reply('{')],
    ['scene_ls', { content: [], structuredContent: { result: { scenes: [{ owners: [] }] } } }],
    ['frame_remove', reply('{')],
    ['frame_end', reply('{"kind":"error","outcome":"removed"}')],
    ['scene_clear_all', { ...reply('cleared'), isError: true }],
  ] satisfies [string, CallToolResult][]) {
    assert.equal(index.apply(name, args, result, 'owner', before), false)
    assert.equal(index.version, before)
    assert.deepEqual(index.titles, ['Report'])
  }
  const row = {
    local_id: 'report',
    frame_id: 'owner\x1fframe',
    owners: [{ connection_id: 'owner' }],
  }
  assert.ok(
    index.apply(
      'scene_ls',
      {},
      reply(JSON.stringify({ result: { scenes: [row] } })),
      'owner',
      before,
    ),
  )
  assert.deepEqual(index.titles, ['Report'])
})

test('clearing one scene cancels only its last frame deadline; clear-all cancels the rest', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const index = new SceneIndex()
  let changes = 0
  for (const id of ['a', 'b', 'c']) {
    index.apply(
      'scene_show',
      { scene_id: id, frame_ttl_seconds: id === 'c' ? 2 : 1 },
      reply(`shown:${id}`),
      'owner',
      index.version,
      () => changes++,
    )
  }
  index.apply('scene_clear', { scene_id: 'a' }, reply('cleared'), 'owner', index.version)
  assert.deepEqual(index.titles, ['b', 'c'])
  t.mock.timers.tick(1000)
  assert.deepEqual(index.titles, ['c'])
  assert.equal(changes, 1)
  index.apply('scene_clear_all', {}, reply('cleared'), 'owner', index.version)
  const version = index.version
  t.mock.timers.tick(1000)
  assert.deepEqual(index.titles, [])
  assert.equal(index.version, version)
  assert.equal(changes, 1)
})

test('table expiry beyond the Node timer limit waits for the remaining interval', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const index = new SceneIndex()
  const maxDelay = 2 ** 31 - 1
  const frame = { frame_id: 'jobs', ttl_seconds: Math.ceil(maxDelay / 1000) }
  index.apply(
    'scene_table',
    { scene_id: 'queue', title: ' ', frame },
    reply('shown:queue'),
    'owner',
    0,
  )
  const before = index.version
  t.mock.timers.tick(maxDelay)
  t.mock.timers.tick(frame.ttl_seconds * 1000 - maxDelay - 1)
  assert.deepEqual(index.titles, ['queue'])
  assert.equal(index.version, before)
  t.mock.timers.tick(1)
  assert.deepEqual(index.titles, [])
  assert.equal(index.version, before + 1)
})
