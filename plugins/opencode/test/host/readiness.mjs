import assert from 'node:assert/strict'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { Lux } from '../../src/rpc.ts'

// Drive a real Display. The server event must not start a turn, consume a
// payload, or expose the topic. Recheck both owners before and after receipt.
export async function readiness({ client, session, location, expectWake }, demo, artifacts) {
  const rpc = client.rpc(Lux)
  const a = await session('Notice recipient'), b = await session('Other owner')
  const pending = async s => (await rpc.pending({sessionID:s.id}, {location})).pending
  const topic = 'private.demo'
  const scene_id = 'notices'
  const elements = [
    {kind:'checkbox', id:'approved', label:'Approve'},
    {kind:'button', id:'submit', label:'Submit form', publish:{topic, payload:{action:'submit'}}},
    {kind:'tree', id:'tree', label:'Cases', selection_mode:'single',
      handlers:[{event:'node_selected',publish:[topic]}], nodes:[{id:'leaf',label:'Select this case'}]},
    {kind:'markdown',id:'doc',content:'[Review the selected case](docs/check.md)',
      handlers:[{event:'link_clicked',factory:'noop',wrap:[{decorator:'publish',topics:[topic]}]}]},
  ]
  for (const s of [a,b]) assert.match(await s.call('topic_subscribe',{topic}),/^subscribed:/)
  assert.equal(await a.call('menu_set',{menus:[{label:'Review',items:[{label:'Accept',id:'accept'}]}]}),'ok')
  assert.equal(await a.call('scene_show',{scene_id,elements,frame_lifetime:'owned'}),'shown:notices')
  const request = { signal: AbortSignal.timeout(30000) }
  let rects
  while (!rects?.doc) {
    const tree = JSON.parse(await a.call('scene_inspect',{scene_id,want_geometry:true}))
    rects = tree.geometry?.elements
    if (!rects?.doc) await delay(100,undefined,request)
  }
  demo('screenshot',join(artifacts,'inbox-notices.png'))
  async function check(id, expected, automatic = false) {
    const signal = AbortSignal.timeout(10000)
    const messages = async () => (await client.message.list({sessionID:a.id})).data.length
    const before = await messages()
    const wakes = async s => (await client.message.list({sessionID:s.id})).data.filter(m =>
      m.type === 'synthetic' && JSON.stringify(m).includes('Lux input is waiting')).length
    const count = await wakes(a)
    const turn = automatic && expectWake(id === 'menu' ? 'lux.menu' : topic, scene_id)
    if (id === 'menu') {
      // The private Linux Display has one project and one agent menu.
      demo('click', 130, 10)
      demo('screenshot', join(artifacts,'inbox-menu.png'))
      demo('click', 135, 32)
    } else {
      const {rect} = rects[id]
      // The tree's first line is its label. Its single leaf is the last row.
      const y = id === 'tree' ? rect.y + rect.height - 7 : rect.y + (id === 'doc' ? 19 : 8)
      demo('click', Math.round(rect.x + 32), Math.round(y), '--expect-event')
    }
    if (automatic) {
      while (turn.results.length < 2) await delay(50,undefined,{signal})
      await client.experimental.session.wait({sessionID:a.id},{signal})
      assert.match(turn.results[0],expected)
      assert.match(turn.results[1], /approved.*true/)
      assert.equal(await wakes(a), count + 1)
      assert.equal(await wakes(b), 0)
      assert.equal(await pending(b),false)
      assert.equal(await a.call('topic_recv'),'none')
      console.log(`${id}: one resumed turn received the matching topic and inspected the form`)
      return
    }
    while (!await pending(a)) await delay(50, undefined, {signal})
    assert.equal(await pending(b),false)
    assert.equal(await messages(),before)
    assert.match(await a.call('topic_recv'),expected)
    while (await pending(a)) await delay(50,undefined,{signal})
    assert.equal(await a.call('topic_recv'),'none')
    console.log(`${id}: only owner notified, single receive, no automatic turn`)
  }
  await check('submit',/submit/)
  await check('tree',/node_selected|leaf/)
  await check('doc',/docs\/check.md/)
  await check('menu',/lux.menu:.*accept/)
  const {rect} = rects.approved
  demo('click',Math.round(rect.x+7),Math.round(rect.y+8),'--expect-event')
  assert.equal((await rpc.wake({sessionID:a.id,enabled:true},{location})).enabled,true)
  await check('submit',/submit/,true)
  await check('doc',/docs\/check.md/,true)
  await check('menu',/lux.menu:.*accept/,true)
  assert.equal((await rpc.wake({sessionID:a.id,enabled:false},{location})).enabled,false)
  await a.call('scene_clear',{scene_id})
  await a.call('menu_set',{menus:[]})
}
