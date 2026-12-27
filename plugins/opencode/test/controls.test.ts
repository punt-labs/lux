import test from 'node:test'
import assert from 'node:assert/strict'
import { options, pick, rows } from '../src/controls.ts'
import widthOf from 'string-width'

const state = {
  status: 'connected' as const,
  wake: true,
  scenes: ['Release checklist', 'Deployment settings', 'Test results'],
}
const text = (items: ReturnType<typeof rows>) =>
  items.map((r) => r.parts.map((p) => p.text).join(''))

test('expanded and collapsed summaries show just the owner’s controls and titles', () => {
  assert.deepEqual(text(rows(30, false, state)), [
    '▼ Lux',
    '• Connected',
    '  Wake on            /lux/wake',
    '  3 scenes',
    ...state.scenes.map((s) => `    ${s}`),
  ])
  assert.deepEqual(text(rows(30, true, state)), ['▶ Lux (3 scenes · wake)'])
  assert.deepEqual(text(rows(30, true, { ...state, wake: false, scenes: [] })), ['▶ Lux (idle)'])
  for (const status of ['disconnected', 'disabled'] as const) {
    const output = rows(30, false, { ...state, status })
    assert.equal(output.length, 2)
    assert.equal(output[1]?.action, status === 'disabled' ? 'enable' : 'connect')
  }
})

test('wake intent stays visible when the grant is paused and while the save retries', () => {
  const paused = { ...state, wake: false, wakeRequested: true, delivery: 'retrying' as const }
  assert.match(text(rows(40, false, paused)).join(' '), /Wake on · paused.*Delivery retrying/)
  const offline = { ...paused, status: 'disconnected' as const, delivery: 'saving' as const }
  assert.match(text(rows(40, false, offline)).join(' '), /Wake on · paused.*Delivery saving/)
  assert.equal(rows(40, false, offline)[2]?.action, 'wake')
  assert.ok(text(rows(16, false, offline)).every((line) => widthOf(line) <= 16))
  assert.match(text(rows(16, false, offline)).join(' '), /Wake paused.*Saving/)
  assert.match(text(rows(50, true, paused))[0] ?? '', /wake paused/)
  const denied = { ...paused, delivery: 'denied' as const }
  assert.match(text(rows(32, false, denied)).join(' '), /Delivery denied/)
  assert.match(text(rows(32, true, denied)).join(' '), /delivery denied/)
  assert.doesNotMatch(
    text(rows(32, true, { ...state, delivery: 'denied' })).join(' '),
    /wake denied/,
  )
})

test('empty, unavailable and narrow summaries preserve the right recovery action', () => {
  assert.deepEqual(text(rows(30, false)), ['▼ Lux'])
  assert.match(text(rows(30, false, { ...state, status: 'permission' }))[1] ?? '', /Allow Lux ping/)
  assert.match(text(rows(30, false, { ...state, status: 'reconnecting' }))[1] ?? '', /Reconnecting/)
  assert.deepEqual(text(rows(30, true, undefined, false)), ['Lux (…)'])
  assert.deepEqual(text(rows(30, true, { ...state, status: 'offline' })), [
    '▶ Lux (display offline)',
  ])
  assert.equal(rows(30, false, { ...state, status: 'offline' })[1]?.action, 'connect')
  assert.deepEqual(text(rows(9, true, { ...state, status: 'disconnected' })), ['▶ Lux !'])
  assert.deepEqual(text(rows(4, true, state, false)), ['Lux'])
  assert.deepEqual(text(rows(30, false, { ...state, scenes: ['  '] })).slice(-2), [
    '  1 scene',
    '    Untitled',
  ])
})

test('picker offers actions, not model prompts, and cancel or a switch stops dispatch', async () => {
  const values: string[] = options.map((option) => option.value)
  assert.equal(values.length, new Set(values).size)
  assert.ok(options.every((item) => `${item.title} ${item.description}`.length <= 49))
  for (const verb of [
    'status',
    'scene-show',
    'scene-ls',
    'frame-ls',
    'display-screenshot',
    'topic-recv',
  ]) {
    assert.ok(values.includes(verb))
  }
  let id = 'first'
  assert.equal(
    await pick(
      () => id,
      async () => undefined,
    ),
    undefined,
  )
  assert.equal(
    await pick(
      () => id,
      async () => 'ping',
    ),
    'ping',
  )
  assert.equal(
    await pick(
      () => id,
      async () => {
        id = 'second'
        return 'scene-clear'
      },
    ),
    undefined,
  )
})

test('long titles wrap safely; command rows fit terminal columns', () => {
  const title = '試験'.repeat(15)
  for (const width of [8, 14, 22, 32, 44, 58, 120]) {
    const lines = text(rows(width, false, { ...state, scenes: [title + '\n\x1b'] }))
    assert.ok(lines.every((line) => widthOf(line) <= width && !/\p{Cc}/u.test(line)))
    assert.equal(lines.slice(4).join('').replaceAll(' ', ''), title)
  }
})
