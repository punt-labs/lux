import assert from 'node:assert/strict'
import test from 'node:test'
import type { Hub } from '../opencode/src/hub.ts'
import { Scenes, type SceneTool } from './scenes.ts'
import type { Owner } from './session.ts'

function fixture(call: Hub['call']): Owner {
  const lost = new AbortController().signal
  const close = async (): Promise<void> => undefined
  return {
    lost,
    close,
    topics: { change: close, mayReceive: (topic: string): boolean => topic === 'board' },
    authorize: close,
    hub: { connectionID: 'me', call, close },
  }
}

await test('strict model schemas omit lookaround while Lux still rejects reserved topics', async (): Promise<void> => {
  const tools: SceneTool[] = []
  const scenes = new Scenes((): undefined => undefined)
  scenes.register({
    registerTool(tool: SceneTool): void {
      tools.push(tool)
    },
  })
  for (const tool of tools) {
    assert.doesNotMatch(JSON.stringify(tool.parameters), /\(\?<?[!=]/u, tool.name)
    if (!['lux_topic_publish', 'lux_topic_subscribe', 'lux_topic_unsubscribe'].includes(tool.name)) continue
    await assert.rejects(tool.execute('1', { topic: 'lux.menu' }, undefined), /Invalid/)
    await assert.rejects(tool.execute('2', { topic: 'luxury.menu' }, undefined), /No active Lux/)
  }
})

await test('registered tools and commands use the same validated owner', async (): Promise<void> => {
  const tools = new Map<string, SceneTool>()
  const owner = fixture(async (name: string, args: Record<string, unknown>) => {
    if (name === 'topic_publish') return { content: [{ type: 'text', text: 'delivered:1' }] }
    assert.equal(name, 'scene_show')
    assert.deepEqual(args, { scene_id: 'board', elements: [{ kind: 'text', id: 'turn' }] })
    return { content: [{ type: 'text', text: 'shown:board' }] }
  })
  const scenes = new Scenes((): Owner => owner)
  scenes.register({
    registerTool(tool: SceneTool): void {
      tools.set(tool.name, tool)
    },
  })
  assert.equal(tools.size, 9)
  const publish = tools.get('lux_topic_publish')
  assert.ok(publish)
  const sent = await publish.execute('manual', { topic: 'board' }, undefined)
  assert.equal(sent.content[0].text, 'delivered:1')
  for (const item of tools.values()) assert.equal(item.executionMode, 'sequential')
  const tool = tools.get('lux_scene_show')
  assert.ok(tool)
  const args = { scene_id: 'board', elements: [{ kind: 'text', id: 'turn' }] }
  assert.equal((await tool.execute('1', args, new AbortController().signal)).content[0].text, 'shown:board')
  assert.equal(await scenes.command(`scene-show ${JSON.stringify(args)}`), 'shown:board')
  await assert.rejects(tool.execute('2', { ...args, session_key: 'other' }, undefined), /Invalid arguments/)
  await assert.rejects(scenes.command('scene-clear {"scene_id":"peer\\u001fboard"}'), /Invalid arguments/)
  await assert.rejects(scenes.command('scene-show {'), /JSON/)
  await assert.rejects(scenes.command('scene-clear-all'), /Use/)
})

await test('only direct user publications may feed an active wake subscription', async (): Promise<void> => {
  const owner = fixture(async () => ({ content: [{ type: 'text', text: 'sent' }] }))
  let enabled = true
  const scenes = new Scenes(
    (): Owner => owner,
    (): boolean => enabled,
  )
  let publish: SceneTool | undefined
  scenes.register({
    registerTool(tool: SceneTool): void {
      if (tool.name === 'lux_topic_publish') publish = tool
    },
  })
  assert.ok(publish)
  await assert.rejects(publish.execute('1', { topic: 'board' }, undefined), /self-publication/)
  assert.equal(await scenes.command('topic-publish {"topic":"board"}'), 'sent')
  assert.equal((await publish.execute('2', { topic: 'other' }, undefined)).content[0].text, 'sent')
  enabled = false
  assert.equal((await publish.execute('3', { topic: 'board' }, undefined)).content[0].text, 'sent')
})

await test('a board can request floating on first show without forcing the layout later', async (): Promise<void> => {
  const sent: Record<string, unknown>[] = []
  const owner = fixture(async (_name: string, args: Record<string, unknown>) => {
    sent.push(args)
    return { content: [{ type: 'text', text: 'shown:board' }] }
  })
  const scenes = new Scenes((): Owner => owner)
  const board = { scene_id: 'board', elements: [] }
  const first = { ...board, frame_flags: { floating: true } }
  await scenes.command(`scene-show ${JSON.stringify(first)}`)
  await scenes.command(`scene-show ${JSON.stringify(board)}`)
  assert.deepEqual(sent, [first, board])
  await assert.rejects(
    scenes.command('scene-show {"scene_id":"board","elements":[],"frame_flags":{"floating":"false"}}'),
    /Invalid arguments/,
  )
})

await test('inspection recognizes structured errors even without the transport error flag', async (): Promise<void> => {
  let text = JSON.stringify({ kind: 'error', code: 'not_found', reason: 'no such board' })
  const owner = fixture(async () => ({ content: [{ type: 'text', text }], isError: false }))
  const scenes = new Scenes((): Owner => owner)
  const inspect = 'scene-inspect {"scene_id":"board"}'
  await assert.rejects(scenes.command(inspect), /no such board/)
  text = '{}'
  await assert.rejects(scenes.command(inspect), /inspection/)
  text = JSON.stringify({ kind: 'ok', scene_id: 'board', elements: [] })
  assert.equal(await scenes.command(inspect), text)
})

await test('only expose owned IDs; fail closed on malformed or uncertain replies', async (): Promise<void> => {
  const rows = ['me', 'other'].map((connection_id: string) => ({
    local_id: connection_id,
    owners: [{ connection_id }],
  }))
  let text = JSON.stringify({ scenes: rows, frames: ['private'] })
  let isError = false
  let current: Owner | undefined
  const scenes = new Scenes((): Owner | undefined => current)
  await assert.rejects(scenes.command('scene-ls'), /connect/)
  current = fixture(async () => ({ content: [{ type: 'text', text }], isError }))
  assert.equal(await scenes.command('scene-ls'), '["me"]')
  text = '{}'
  await assert.rejects(scenes.command('scene-ls'), /roster/)
  isError = true
  await assert.rejects(scenes.command('scene-clear {"scene_id":"board"}'), /\{\}/)
  text = 'private peer metadata'
  await assert.rejects(scenes.command('scene-ls'), { message: 'Invalid Lux scene roster.' })
  isError = false
  await assert.rejects(scenes.command('scene-ls'), { message: 'Invalid Lux scene roster.' })
  current = fixture(async () => {
    throw Error('network')
  })
  await assert.rejects(scenes.command('scene-ls'), /uncertain/)
  current = fixture(async () => {
    current = undefined
    return { content: [] }
  })
  await assert.rejects(scenes.command('scene-ls'), /owner changed/)
})
