import assert from 'node:assert/strict'
import test from 'node:test'
import { formatResult } from '../src/results.ts'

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
  for (const [name, text] of [['status', 'Lux repo integration: enabled (private)\nLux display preference: manual'],
    ['enablement', 'Lux repo integration: off'], ['ping', 'pong rtt=0.018s']] as const) {
    const result = await formatResult(name, reply(text))
    assert.equal(result.text, text)
    assert.doesNotMatch(result.history, /private/)
  }
})

test('typed failures, text failures, malformed and empty responses do not report success', async () => {
  for (const input of [reply('error: private'), { ...reply('private'), isError: true },
    { content: [], structuredContent: { kind: 'error', reason: 'private' } },
    reply('{"kind":"error","reason":"private"}'), reply('timeout'), reply('not running'),
    reply('{invalid'), { content: [] }, { content: [null] } as never]) {
    const result = await formatResult('scene_inspect', input)
    assert.equal(result.error, true, JSON.stringify(input))
    assert.doesNotMatch(result.history + result.summary, /private/)
    if (JSON.stringify(input).includes('private')) assert.match(result.text, /private/)
  }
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
