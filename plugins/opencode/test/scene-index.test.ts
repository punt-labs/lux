import assert from 'node:assert/strict'
import test from 'node:test'
import { SceneIndex } from '../src/scene-index.ts'

test('a quarantined scene does not appear as live', () => {
  const index = new SceneIndex()
  const scene = {
    owners: [{ connection_id: 'owner' }],
    frame_id: 'frame',
    local_id: 'broken',
    status: 'quarantined',
  }
  index.apply('scene_ls', {}, { content: [], structuredContent: { scenes: [scene] } }, 'owner', 0)
  assert.deepEqual(index.titles, [])
})

test('a frame stays listed until removal is confirmed', () => {
  const index = new SceneIndex()
  index.apply(
    'scene_show',
    { scene_id: 'demo' },
    { content: [{ type: 'text', text: 'shown:demo' }] },
    'owner',
    0,
  )
  for (const outcome of ['owner_asked', 'removed']) {
    index.apply(
      'frame_end',
      { frame_id: 'demo' },
      { content: [], structuredContent: { result: { kind: 'ok', outcome } } },
      'owner',
      index.version,
    )
    assert.deepEqual(index.titles, outcome === 'removed' ? [] : ['demo'])
  }
})

test('a table uses its own title and nested frame identifier', () => {
  const index = new SceneIndex()
  index.apply(
    'scene_table',
    { scene_id: 'jobs', title: 'Results', frame: { frame_id: 'tasks' } },
    { content: [{ type: 'text', text: 'shown:jobs' }] },
    'owner',
    0,
  )
  assert.deepEqual(index.titles, ['Results'])
  index.apply(
    'frame_end',
    { frame_id: 'tasks' },
    { content: [], structuredContent: { kind: 'error', code: 'rejected' } },
    'owner',
    index.version,
  )
  assert.deepEqual(index.titles, ['Results'])
  index.apply('frame_remove', { frame_id: 'tasks' }, { content: [] }, 'owner', index.version)
  assert.deepEqual(index.titles, [])
})

test('a frame deadline removes all its titles; a permanent replacement cancels expiry', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const index = new SceneIndex()
  const show = (id: string, frame: string, ttl?: number) =>
    index.apply(
      'scene_show',
      { scene_id: id, frame_id: frame, frame_ttl_seconds: ttl },
      { content: [{ type: 'text', text: `shown:${id}` }] },
      'owner',
      index.version,
    )
  show('first', 'a', 1)
  show('second', 'a', 2)
  show('third', 'b', 1)
  show('third', 'b')
  t.mock.timers.tick(1001)
  assert.deepEqual(index.titles, ['first', 'second', 'third'])
  t.mock.timers.tick(1000)
  assert.deepEqual(index.titles, ['third'])
})

test('only owned scenes survive listing; a delayed roster cannot resurrect a removed frame', () => {
  const index = new SceneIndex()
  const listing = {
    content: [],
    structuredContent: {
      scenes: ['owner', 'peer'].map((connection_id) => ({
        owners: [{ connection_id }],
        frame_id: connection_id + '\x1freview',
        local_id: connection_id + '-scene',
      })),
    },
  }
  index.apply('scene_ls', {}, listing, 'owner', 0)
  assert.deepEqual(index.titles, ['owner-scene'])
  const before = index.version
  index.apply('frame_remove', { frame_id: 'review' }, { content: [] }, 'owner', before)
  index.apply('scene_ls', {}, listing, 'owner', before)
  assert.deepEqual(index.titles, [])
})
