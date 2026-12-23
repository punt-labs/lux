import assert from 'node:assert/strict'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { inspectScene, rectangle } from './inspection.mjs'

const table = {
  kind: 'table',
  id: 'jobs',
  columns: ['Check', 'Tests', 'Status'],
  rows: [
    ['Native commands', 28, 'Passed'],
    ['Hub integration', 212, 'Passed'],
    ['MCP snapshots', 89, 'Passed'],
  ],
  flags: ['row_bg', 'borders', 'sortable'],
  column_align: ['left', 'right', 'left'],
}
const topic = 'form.submit.visual'
const scenes = {
  table: [{ kind: 'text', id: 'heading', content: 'Verification results' }, table],
  dashboard: [
    {
      kind: 'group',
      id: 'metrics',
      layout: 'columns',
      children: ['329 tests', '3 suites', '0 failures'].map((content, index) => ({
        kind: 'text',
        id: `m${index}`,
        content,
      })),
    },
    {
      kind: 'plot',
      id: 'trend',
      label: 'Tests per suite',
      series: [{ label: 'Tests', x: [1, 2, 3], y: [28, 212, 89] }],
    },
    table,
  ],
  markdown: [
    {
      kind: 'markdown',
      id: 'release',
      content:
        '# Release checklist\n\n## Desktop\n\n- Verify **local** permissions.\n- Keep terminal sessions open.\n\n## Commands\n\nRun `/lux/ping` to check the Display.',
    },
  ],
  form: [
    { kind: 'text', id: 'question', content: 'Which checks should run?' },
    { kind: 'checkbox', id: 'integration', label: 'Include integration tests' },
    {
      kind: 'button',
      id: 'submit',
      label: 'Run checks',
      publish: { topic, payload: { scene_id: 'form', element_id: 'submit' } },
    },
  ],
}

/**
 * Send each skill through a command turn and verify the painted element IDs.
 * For the form, subscribe before rendering and verify both delivery and state.
 * @param {import('./open-code.mjs').OpenCodeHost} host
 * @param {import('./inspection.mjs').Demo} demo
 * @param {string} artifacts Directory for per-skill screenshots.
 */
export async function visualSkills({ session }, demo, artifacts) {
  const s = await session('Skills')
  for (const [scene_id, elements] of Object.entries(scenes)) {
    const skill = `lux/scene-${scene_id}`
    if (scene_id === 'form') {
      await s.call('topic_subscribe', { topic })
    }
    const args = {
      scene_id,
      frame_id: scene_id,
      title: `Lux ${scene_id}`,
      frame_lifetime: 'owned',
      elements,
    }
    assert.equal(await s.call('scene_show', args, undefined, skill), `shown:${scene_id}`)
    const last = elements.at(-1)
    assert.ok(last, `Empty scene for ${skill}`)
    let tree
    for (let i = 0; i < 10; ++i) {
      tree = inspectScene(await s.call('scene_inspect', { scene_id, want_geometry: true }))
      if (tree.geometry?.elements?.[last.id]) {
        break
      }
      await delay(100)
    }
    assert.ok(tree?.geometry?.elements?.[last.id], `No painted geometry for ${skill}`)
    assert.deepEqual(
      tree.elements.map((e) => e.id),
      elements.map((e) => e.id),
    )
    demo('screenshot', join(artifacts, `skill-${scene_id}.png`))
    if (scene_id === 'form') {
      for (const key of ['integration', 'submit']) {
        const rect = rectangle(tree.geometry.elements, key)
        demo(
          'click',
          Math.round(rect.x + 5),
          Math.round(rect.y + rect.height / 2),
          '--expect-event',
        )
      }
      assert.match(await s.call('topic_recv', { timeout_seconds: 2 }), /event:form.submit.visual:/)
      const data = inspectScene(await s.call('scene_inspect', { scene_id }))
      assert.equal(data.elements.find((e) => e.id === 'integration')?.resolved_props?.value, true)
      await s.call('topic_unsubscribe', { topic })
    }
    await s.call('scene_clear', { scene_id })
    console.log(`/${skill}: skill reached the provider, scene painted and inspected`)
  }
}
