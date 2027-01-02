import assert from 'node:assert/strict'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { Lux } from '../../src/rpc.ts'
import { afterShow, inspectScene, rectangle } from './inspection.mjs'

/** @import { OpenCodeHost, ProbeSession } from './open-code.mjs' */

/**
 * Verify that only the owner learns about input. Before opting into wake,
 * notification must leave the payload queued and the transcript unchanged.
 * Once enabled, one automatic turn must receive and inspect the form.
 * @param {OpenCodeHost} host
 * @param {import('./inspection.mjs').Demo} demo
 * @param {string} artifacts Directory for screenshots of the private Display.
 */
export async function readiness({ client, session, location, expectWake }, demo, artifacts) {
  const rpc = client.rpc(Lux)
  const a = await session('Notice recipient')
  const b = await session('Other owner')
  /** @param {ProbeSession} s */
  const pending = async (s) => (await rpc.pending({ sessionID: s.id }, { location })).pending
  const topic = 'private.demo'
  const scene_id = 'notices'
  const elements = [
    { kind: 'checkbox', id: 'approved', label: 'Approve' },
    {
      kind: 'button',
      id: 'submit',
      label: 'Submit form',
      publish: { topic, payload: { action: 'submit' } },
    },
    {
      kind: 'tree',
      id: 'tree',
      label: 'Cases',
      selection_mode: 'single',
      handlers: [{ event: 'node_selected', publish: [topic] }],
      nodes: [{ id: 'leaf', label: 'Select this case' }],
    },
    {
      kind: 'markdown',
      id: 'doc',
      content: '[Review the selected case](docs/check.md)',
      handlers: [
        {
          event: 'link_clicked',
          factory: 'noop',
          wrap: [{ decorator: 'publish', topics: [topic] }],
        },
      ],
    },
  ]
  for (const s of [a, b]) {
    assert.match(await s.call('topic_subscribe', { topic }), /^subscribed:/)
  }
  assert.equal(
    await a.call('menu_set', {
      menus: [{ label: 'Review', items: [{ label: 'Accept', id: 'accept' }] }],
    }),
    'ok',
  )
  assert.equal(
    await a.call('scene_show', { scene_id, elements, frame_lifetime: 'owned' }),
    'shown:notices',
  )
  const request = { signal: AbortSignal.timeout(30000) }
  async function waitForPaint() {
    for (;;) {
      const tree = inspectScene(await afterShow(a, scene_id))
      const painted = tree.geometry?.elements
      if (painted?.doc) {
        return painted
      }
      await delay(100, undefined, request)
    }
  }
  const rects = await waitForPaint()
  demo('screenshot', join(artifacts, 'inbox-notices.png'))
  /**
   * @param {'submit'|'tree'|'doc'|'menu'} id
   * @param {RegExp} expected
   * @param {boolean} [automatic]
   */
  async function check(id, expected, automatic = false) {
    const signal = AbortSignal.timeout(10000)
    const messages = async () => (await client.message.list({ sessionID: a.id })).data.length
    const before = await messages()
    /** @param {ProbeSession} s */
    const wakes = async (s) =>
      (await client.message.list({ sessionID: s.id })).data.filter(
        (m) => m.type === 'synthetic' && JSON.stringify(m).includes('Lux input is waiting'),
      ).length
    const count = await wakes(a)
    const turn = automatic && expectWake(id === 'menu' ? 'lux.menu' : topic, scene_id)
    if (id === 'menu') {
      // The private Linux Display has one project and one agent menu.
      demo('click', 152, 15)
      demo('screenshot', join(artifacts, 'inbox-menu.png'))
      demo('click', 155, 49)
    } else {
      const rect = rectangle(rects, id)
      // The tree's first line is its label. Its single leaf is the last row.
      const y = id === 'tree' ? rect.y + rect.height - 7 : rect.y + (id === 'doc' ? 19 : 8)
      demo('click', Math.round(rect.x + 32), Math.round(y), '--expect-event')
    }
    if (turn) {
      while (turn.results.length < 2 && !signal.aborted) {
        await delay(50)
      }
      if (signal.aborted) {
        assert.fail(
          `${id}: wake returned ${turn.results.length} results; owner pending: ${await pending(a)}, synthetic turns: ${(await wakes(a)) - count}`,
        )
      }
      await client.experimental.session.wait({ sessionID: a.id }, { signal })
      const [event, inspection] = turn.results
      assert.ok(event && inspection, 'Expected both receive and inspect results')
      assert.match(event, expected)
      assert.match(inspection, /approved.*true/)
      assert.equal(await wakes(a), count + 1)
      assert.equal(await wakes(b), 0)
      assert.equal(await pending(b), false)
      assert.equal(await a.call('topic_recv'), 'none')
      console.log(`${id}: one resumed turn received the matching topic and inspected the form`)
      return
    }
    while (!(await pending(a))) {
      await delay(50, undefined, { signal })
    }
    assert.equal(await pending(b), false)
    assert.equal(await messages(), before)
    assert.match(await a.call('topic_recv'), expected)
    while (await pending(a)) {
      await delay(50, undefined, { signal })
    }
    assert.equal(await a.call('topic_recv'), 'none')
    console.log(`${id}: only owner notified, single receive, no automatic turn`)
  }
  await check('submit', /submit/)
  await check('tree', /node_selected|leaf/)
  await check('doc', /docs\/check.md/)
  await check('menu', /lux.menu:.*accept/)
  const rect = rectangle(rects, 'approved')
  demo('click', Math.round(rect.x + 7), Math.round(rect.y + 8), '--expect-event')
  assert.equal((await rpc.wake({ sessionID: a.id, enabled: true }, { location })).enabled, true)
  await check('submit', /submit/, true)
  await check('doc', /docs\/check.md/, true)
  await check('menu', /lux.menu:.*accept/, true)
  /** @param {ProbeSession} s */
  const sidebar = (s) => rpc.sidebar({ sessionID: s.id }, { location })
  assert.deepEqual((await sidebar(a)).scenes, [scene_id])
  const sameName = {
    scene_id,
    frame_lifetime: 'owned',
    elements: [{ kind: 'text', id: 'note', content: 'Review' }],
  }
  assert.equal(await b.call('scene_show', { ...sameName, title: 'Peer review' }), 'shown:notices')
  assert.deepEqual((await sidebar(b)).scenes, ['Peer review'])
  // Select the original frame explicitly in the isolated Display before closing it.
  const target = rectangle(await waitForPaint(), 'approved')
  demo('click', Math.round(target.x + 7), Math.round(target.y + 8), '--expect-event')
  const beforeClose = (await client.message.list({ sessionID: a.id })).data.length
  demo('key', 'ctrl+shift+w')
  demo('screenshot', join(artifacts, 'sidebar-after-close.png'))
  const deadline = AbortSignal.timeout(5000)
  while ((await sidebar(a)).scenes.length && !deadline.aborted) {
    await delay(50)
  }
  assert.deepEqual(
    await sidebar(a),
    { status: 'connected', wake: true, scenes: [] },
    'Display close must clear the sidebar without a tool call',
  )
  assert.equal((await client.message.list({ sessionID: a.id })).data.length, beforeClose)
  assert.equal(await pending(a), false)
  assert.equal(await pending(b), false)
  assert.deepEqual((await sidebar(b)).scenes, ['Peer review'])
  assert.equal(await a.call('scene_show', { ...sameName, title: 'Reopened' }), 'shown:notices')
  assert.deepEqual((await sidebar(a)).scenes, ['Reopened'])
  assert.deepEqual((await sidebar(b)).scenes, ['Peer review'])
  console.log('Display close cleared the sidebar without a model turn and preserved wake consent')
  assert.equal((await rpc.wake({ sessionID: a.id, enabled: false }, { location })).enabled, false)
  await a.call('scene_clear', { scene_id })
  await b.call('scene_clear', { scene_id })
  await a.call('menu_set', { menus: [] })
}
