import test from 'node:test'
import assert from 'node:assert/strict'
import { command, operation, verbs } from '../src/rpc.ts'
import { readdirSync } from 'node:fs'
import { catalog } from '../src/commands.generated.ts'
import { usage, type Verb } from '../src/arguments.ts'

test('scene listing advertises its optional visibility argument', () => {
  assert.match(usage('scene-ls'), / want_visibility| \[want_visibility/)
  assert.deepEqual(operation(command('lux/scene-ls', 'want_visibility=true')).args, {
    want_visibility: true,
  })
})

test('event and error queries allow a zero count', () => {
  for (const verb of ['event-ls', 'error-ls']) {
    assert.deepEqual(operation(command(`lux/${verb}`, '0')).args, { count: 0 })
    assert.throws(() => command(`lux/${verb}`, '-1'))
  }
})

test('a native scene command accepts a complete JSON array and frame options', () => {
  const input =
    'report [{"id":"t", "kind":"text", "content":"A ] quote \\" here"}] title="Build status" frame_size=[480, 320]'
  assert.deepEqual(command('lux/scene-show', input), { verb: 'scene-show', input })
  assert.deepEqual(operation(command('lux/scene-show', input)), {
    name: 'scene_show',
    args: {
      scene_id: 'report',
      elements: [{ id: 't', kind: 'text', content: 'A ] quote " here' }],
      title: 'Build status',
      frame_size: [480, 320],
    },
  })
})

const examples: Record<Verb, string> = {
  'scene-show': 'report [{"kind":"text", "content":"hi"}] frame_flags={"auto_resize": true}',
  'scene-update': 'report [{"id":"t", "set":{"content":"a } ]"}}]',
  'scene-inspect': 'report want_geometry=true',
  'scene-clear': '"report of the week"',
  'scene-clear-all': '',
  'scene-ls': '',
  'session-ls': '',
  'session-identify': 'mcp-session "Test user" agent=opencode repo="/test repo"',
  'topic-publish': 'form.test {"data": {"answer": [42, "two words"]}}',
  'topic-recv': 'timeout_seconds=60',
  'topic-subscribe': 'form.test',
  'topic-unsubscribe': 'form.test',
  'menu-set': '[{"label": "Run", "items": []}]',
  'menu-ls': '',
  'frame-end': 'frame',
  'frame-ls': '',
  'frame-remove': 'report',
  'callback-pending': '',
  'callback-register': 'run Run the tests',
  'service-register': 'terminal',
  'service-ls': '',
  'display-screenshot': '',
  'display-info': 'mode',
  'event-ls': '12',
  'error-ls': '7',
  status: '',
  ping: '',
}

test('each canonical command is addressable by a native slash and maps to its own operation', () => {
  const files = readdirSync(new URL('../../../plugin/commands/', import.meta.url)).filter((n) =>
    n.endsWith('.md'),
  )
  assert.deepEqual(
    Object.keys(catalog)
      .map((v) => v + '.md')
      .sort(),
    files.sort(),
  )
  assert.deepEqual(Object.keys(examples).sort(), [...verbs].sort())
  for (const verb of verbs) {
    const action = command(`lux/${verb}`, examples[verb])
    assert.equal(operation(action).name, verb.replaceAll('-', '_'))
    assert.throws(() => command(`lux:${verb}`, examples[verb]))
    assert.throws(() => command(verb, examples[verb]))
  }
  assert.equal(operation(command('lux', 'enable')).name, catalog.lux.tool)
  assert.deepEqual(operation(command('lux/scene-inspect', examples['scene-inspect'])).args, {
    scene_id: 'report',
    want_geometry: true,
  })
  assert.deepEqual(operation(command('lux/topic-recv', '0.2')).args, { timeout_seconds: 0.2 })
  assert.deepEqual(operation(command('lux/topic-publish', examples['topic-publish'])).args, {
    topic: 'form.test',
    payload: { data: { answer: [42, 'two words'] } },
  })
  assert.deepEqual(
    operation(command('lux/callback-register', examples['callback-register'])).args,
    { callback_id: 'run', label: 'Run the tests' },
  )
})

test('invalid options, trailing arguments and malformed JSON never execute or echo contents', () => {
  for (const [verb, args] of [
    ['scene-show', 'secret [{]'],
    ['scene-show', 'secret [] frame_size=[1]'],
    ['scene-show', 'secret [] layout=rows layout=grid'],
    ['scene-show', 'secret [] repo=/tmp'],
    ['scene-clear-all', 'secret'],
    ['scene-update', 'secret [] extra'],
    ['scene-inspect', 'secret want_geometry=1'],
    ['menu-set', '{}'],
    ['topic-recv', '61'],
    ['error-ls', '1e3'],
    ['topic-publish', 'secret []'],
    ['frame-end', ''],
    ['display-info', 'anything'],
  ] as const) {
    assert.throws(
      () => command('lux/' + verb, args),
      (e: Error) => e.message.includes(verb) && !e.message.includes('secret'),
    )
  }
})

test('OpenCode slash commands are native and activation is local unless explicit', () => {
  assert.deepEqual(command('lux'), { verb: 'status' })
  assert.deepEqual(command('lux', 'enable'), { verb: 'enable', scope: 'local' })
  assert.deepEqual(command('lux/disable', 'project'), { verb: 'disable', scope: 'project' })
  assert.deepEqual(command('lux/ping'), { verb: 'ping' })
  for (const [name, arg] of [
    ['lux', 'y'],
    ['lux', 'enable extra'],
    ['lux/ping', 'other'],
    ['lux:enable', 'project'],
    ['lux', 'disable project now'],
    ['lux', 'enable /tmp'],
  ] as const) {
    assert.throws(() => command(name, arg))
  }
})
