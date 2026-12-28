import assert from 'node:assert/strict'
import test from 'node:test'
import { formatResult, registerActivity } from '../src/results.ts'
import { present, registerActivityUI } from '../src/presentation.ts'
import type { Plugin } from '@opencode/plugin/tui'

const reply = (text: string) => ({ content: [{ type: 'text' as const, text }] })

test('Hub acceptance does not promise paint; manager history excludes scene and topic data', async () => {
  for (const name of ['scene_show', 'scene_table', 'scene_update']) {
    const result = await formatResult(name, reply('shown:private'))
    assert.match(result.summary, /Hub accepted/)
    assert.doesNotMatch(JSON.stringify(result), /private|painted|shown:/)
  }
  const event = await formatResult('topic_recv', reply('event:private:{"password":"私"}'))
  assert.match(event.text, /私/)
  assert.doesNotMatch(event.summary + event.history, /private|私/)
  assert.match((await formatResult('topic_publish', reply('delivered:0'))).summary, /0/)
})

test('preserve status and ping in the terminal, exclude arbitrary text from history', async () => {
  for (const [name, text] of [
    ['status', 'Lux repo integration: enabled (private)\nLux display preference: manual'],
    ['enablement', 'Lux repo integration: off'],
    ['ping', 'pong rtt=0.018s'],
  ] as const) {
    const result = await formatResult(name, reply(text))
    assert.equal(result.text, text)
    assert.doesNotMatch(result.history, /private/)
  }
})

test('typed failures, text failures, malformed and empty responses do not report success', async () => {
  for (const input of [
    reply('error: private'),
    { ...reply('private'), isError: true },
    { content: [], structuredContent: { kind: 'error', reason: 'private' } },
    reply('{"kind":"error","reason":"private"}'),
    reply('timeout'),
    reply('not running'),
    reply('{invalid'),
    { content: [] },
    { content: [null] } as never,
  ]) {
    const result = await formatResult('scene_inspect', input)
    assert.equal(result.error, true, JSON.stringify(input))
    assert.doesNotMatch(result.history + result.summary, /private/)
    if (JSON.stringify(input).includes('private')) {
      assert.match(result.text, /private/)
    }
  }
})

test('a screenshot refusal that names a restart command reaches the user', async () => {
  const refusals = [
    "error: Run `lux display restart` on the Display's host. The Display speaks protocol 0.10; the Hub speaks 0.11.",
    "error: Run `lux hub restart` on the Hub's host. The Display speaks protocol 0.12; the Hub speaks 0.11.",
    "error: Run `lux display restart` on the Display's host. malformed Ready frame from busy: timeout",
  ]
  for (const refusal of refusals) {
    const result = await formatResult('display_screenshot', reply(refusal))
    assert.equal(result.error, true)
    assert.equal(result.text, refusal)
    assert.equal(result.history, 'display screenshot failed')
  }
  const other = await formatResult('display_screenshot', reply('error: /private/x is full'))
  assert.match(other.text, /Run \/lux\/error-ls to see why\.$/)
  assert.doesNotMatch(other.text, /private/)
})

test('structured results preserve Unicode and strip terminal controls without changing MCP output', async () => {
  const input = { ...reply('duplicate'), structuredContent: { scenes: ['私👩‍💻', 'x'.repeat(5000)] } }
  const before = structuredClone(input)
  const result = await formatResult('scene_ls', input)
  assert.deepEqual(JSON.parse(result.text), input.structuredContent)
  assert.deepEqual(input, before)
  assert.ok(result.history.length < 100)
  assert.doesNotMatch(result.history + result.summary, /私/)
  assert.equal((await formatResult('status', reply('\x1b[31m私\x1b[0m\u202e'))).text, '私')
})

function terminal(width: number) {
  const toast: string[] = []
  const pages: string[] = []
  const route = { type: 'session', sessionID: 'here' }
  const listeners = new Map<string, (event: unknown) => void>()
  const ctx = {
    renderer: { width, height: 20 },
    data: {
      on(type: string, handler: (event: unknown) => void) {
        listeners.set(type, handler)
        return () => listeners.delete(type)
      },
    },
    ui: {
      router: { current: () => route },
      toast: { show: ({ message }: { message: string }) => toast.push(message) },
      dialog: {
        confirm: async ({ message }: { message: string }) => {
          pages.push(message)
          return true
        },
        alert: async ({ message }: { message: string }) => {
          pages.push(message)
        },
      },
    },
  } as unknown as Plugin.Context
  return { ctx, toast, pages, route, listeners }
}

test('paginated dialogs keep complete graphemes on narrow and wide terminals and respect session switches', async () => {
  const text = '👩‍💻私é'.repeat(200)
  const result = await formatResult('scene_inspect', reply(text))
  for (const width of [32, 140]) {
    const { ctx, toast, pages, route } = terminal(width)
    await present(ctx, result, 'other')
    assert.equal(pages.length, 0)
    await present(ctx, result, 'here')
    assert.ok(pages.length > 1)
    assert.equal(pages.join('').replaceAll('\n', ''), text)
    for (const page of pages) {
      assert.ok(page.split('\n').length <= 12)
      assert.doesNotMatch(page, /\n(?:\u0301|\u200d|💻)|👩\n/u)
    }
    assert.deepEqual(toast, [])
    pages.length = 0
    const presenting = present(ctx, result, 'here')
    route.sessionID = 'other'
    await presenting
    assert.ok(pages.length <= 1)
  }
})

test('routine confirmations and short failures are visible without a dialog', async () => {
  const { ctx, toast, pages } = terminal(80)
  for (const message of ['pong rtt=0.010s', 'error: invalid topic']) {
    await present(ctx, await formatResult('ping', reply(message)), 'here')
    assert.equal(toast.at(-1), message)
  }
  assert.deepEqual(pages, [])
})

test('long checkout paths never block the next status or activation command', async () => {
  const { ctx, toast, pages } = terminal(150)
  await present(
    ctx,
    await formatResult(
      'status',
      reply(
        `Lux repo integration: off — /private/${'a'.repeat(200)}\nLux display preference: manual`,
      ),
    ),
    'here',
  )
  assert.deepEqual(pages, [])
  assert.match(toast[0]!, /integration: off/)
  assert.match(toast[0]!, /manual/)
  assert.doesNotMatch(toast[0]!, /private/)
})

test('agent activity preserves direct and mixed Code Mode outputs and reports only current-session Lux activity', async () => {
  let after!: (event: unknown) => void
  await registerActivity({
    tool: {
      hook(name: string, handler: typeof after) {
        assert.equal(name, 'execute.after')
        after = handler
      },
    },
  } as never)
  const { ctx, listeners, toast } = terminal(80)
  const dispose = registerActivityUI(ctx)
  for (const tool of ['lux_scene_show', 'execute', 'other']) {
    const toolCalls = tool === 'execute' ? [{ tool: 'lux.topic_publish' }, { tool: 'other' }] : []
    const result = {
      content: 'shown:private',
      output: { secret: 'private' },
      metadata: { toolCalls },
    }
    const event = { tool, status: 'completed', result }
    after(event)
    assert.equal(event.result.content, result.content)
    assert.deepEqual(event.result.output, { secret: 'private' })
    assert.equal(event.result.metadata.toolCalls, toolCalls)
    for (const sessionID of ['other', 'here']) {
      listeners.get('session.tool.success')!({
        data: { sessionID, metadata: event.result.metadata },
      })
    }
  }
  assert.equal(toast.length, 2)
  assert.match(toast[0]!, /Hub accepted/)
  assert.match(toast[1]!, /topic publish/)
  assert.doesNotMatch(toast.join(''), /private|other/)
  const failed = {
    sessionID: 'here',
    id: 'call',
    assistantMessageID: 'assistant',
    name: 'lux_scene_show',
  }
  listeners.get('session.tool.input.started')!({ data: failed })
  listeners.get('session.tool.failed')!({ data: { ...failed, error: { message: 'private' } } })
  assert.match(toast.at(-1)!, /scene show failed/)
  assert.doesNotMatch(toast.at(-1)!, /private/)
  dispose()
  assert.equal(listeners.size, 0)
})
