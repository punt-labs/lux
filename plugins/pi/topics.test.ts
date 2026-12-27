import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { setImmediate } from 'node:timers/promises'
import type { Owner } from './session.ts'
import { Topics } from './topics.ts'
import { Scenes } from './scenes.ts'

class Fixture {
  saved?: string
  disk = true
  online = true
  readonly calls: string[] = []
  readonly notices: string[] = []
  readonly topics = new Topics(this, (message: string): void => {
    this.notices.push(message)
  })
  async read(): Promise<string | undefined> {
    return this.saved
  }
  async save(value: string): Promise<void> {
    if (!this.disk) throw Error('disk')
    this.saved = value
  }
  owner(): Owner {
    const close = async (): Promise<void> => undefined
    const lost = new AbortController().signal
    return {
      topics: this.topics,
      lost,
      close,
      authorize: close,
      hub: {
        lost,
        close,
        call: async (name: string) => {
          this.calls.push(name)
          return { content: [], isError: !this.online }
        },
      },
    }
  }
}

await test('subscription change is durable, scoped and idempotent', async (): Promise<void> => {
  const f = new Fixture()
  const a = f.owner()
  const b = f.owner()
  const api = new Scenes((): Owner => a)
  await f.topics.restore(a)
  const args = ' {"topic":"game.turn"}'
  assert.equal(f.topics.mayReceive('game.turn'), false)
  assert.equal(await api.command('topic-subscribe' + args), 'subscribed:game.turn')
  assert.equal(f.topics.mayReceive('game.turn'), true)
  await api.command('topic-subscribe' + args)
  await assert.rejects(api.command('topic-subscribe {"topic":"lux.menu"}'), /Invalid/)
  await f.topics.restore(b)
  await assert.rejects(api.command('topic-unsubscribe' + args), /owner changed/)
  assert.equal(await new Scenes((): Owner => b).command('topic-unsubscribe' + args), 'unsubscribed:game.turn')
  await f.topics.restore(f.owner())
  assert.deepEqual(f.calls, ['topic_subscribe', 'topic_subscribe', 'topic_unsubscribe'])
  f.saved = '["lux.menu"]'
  await f.topics.restore(a)
  assert.match(f.notices.join(' '), /Invalid/)
  await f.topics.stop()
})

await test('an ambiguous acknowledgement is reconciled in either direction', async (): Promise<void> => {
  for (const on of [true, false]) {
    const f = new Fixture()
    const owner = f.owner()
    await f.topics.restore(owner)
    if (!on) await f.topics.change(owner, 'board', true)
    const call = owner.hub.call
    owner.hub.call = async (): Promise<never> => {
      throw Error('lost response')
    }
    await assert.rejects(f.topics.change(owner, 'board', on), /Retrying/)
    owner.hub.call = call
    await f.topics.change(owner, 'board', !on)
    assert.equal(f.calls.at(-1), on ? 'topic_unsubscribe' : 'topic_subscribe')
    await f.topics.stop()
  }
})

await test('a rejected topic cannot starve another unsubscribe', async (): Promise<void> => {
  const f = new Fixture()
  const owner = f.owner()
  await f.topics.restore(owner)
  await f.topics.change(owner, 'board', true)
  const calls: string[] = []
  owner.hub.call = async (name: string, args: Record<string, unknown>) => {
    calls.push(`${name}:${String(args.topic)}`)
    return { content: [], isError: args.topic === 'blocked' }
  }
  await assert.rejects(f.topics.change(owner, 'blocked', true), /Retrying/)
  await f.topics.change(owner, 'board', false)
  assert.equal(calls[1], 'topic_unsubscribe:board')
  await f.topics.change(owner, 'other', true)
  assert.ok(calls.includes('topic_subscribe:other'))
  await f.topics.stop()
})

await test('cancellation during save or authorization undoes the new subscription', async (): Promise<void> => {
  for (const stage of ['save', 'authorize']) {
    const f = new Fixture()
    const owner = f.owner()
    await f.topics.restore(owner)
    const cancel = new AbortController()
    if (stage === 'save')
      f.save = async (value: string): Promise<void> => {
        f.saved = value
        cancel.abort()
      }
    else owner.authorize = async (): Promise<void> => cancel.abort()
    await assert.rejects(f.topics.change(owner, 'board', true, cancel.signal), { name: 'AbortError' })
    assert.deepEqual(f.calls, [])
    assert.equal(f.saved, '[]')
    await f.topics.stop()
  }
})

await test('lost transport reports retained subscription intent and restores it on reconnect', async (): Promise<void> => {
  const f = new Fixture()
  const lost = new AbortController()
  const owner = { ...f.owner(), lost: lost.signal }
  await f.topics.restore(owner)
  f.save = async (value: string): Promise<void> => {
    f.saved = value
    lost.abort()
  }
  await assert.rejects(f.topics.change(owner, 'board', true), /saved.*reconnect/)
  await f.topics.restore(f.owner())
  assert.deepEqual(f.calls, ['topic_subscribe'])
  await f.topics.stop()
})

await test('a refused restore leaves an owner available for unsubscribe', async (): Promise<void> => {
  const f = new Fixture()
  const owner = f.owner()
  f.saved = '["board"]'
  f.online = false
  await f.topics.restore(owner)
  assert.match(f.notices.join(' '), /Retrying/)
  f.online = true
  await f.topics.change(owner, 'board', false)
  assert.equal(f.saved, '[]')
  await f.topics.stop()
})

await test('cancelled queued changes never reach disk or the Hub', async (): Promise<void> => {
  const f = new Fixture()
  const owner = f.owner()
  await f.topics.restore(owner)
  const gate = Promise.withResolvers<void>()
  owner.authorize = (): Promise<void> => gate.promise
  const first = f.topics.change(owner, 'first', true)
  await setImmediate()
  const cancel = new AbortController()
  const pending = f.topics.change(owner, 'second', true, cancel.signal)
  cancel.abort()
  gate.resolve()
  await first
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(f.saved, '["first"]')
  await f.topics.stop()
})

await test('read failure retries without overwriting an unknown subscription list', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const owner = f.owner()
  f.saved = 'invalid'
  await f.topics.restore(owner)
  await assert.rejects(f.topics.change(owner, 'new', true), /unreadable/)
  assert.equal(f.saved, 'invalid')
  f.saved = '["lux.menu"]'
  t.mock.timers.tick(500)
  await setImmediate()
  assert.deepEqual(f.calls, [])
  await assert.rejects(f.topics.change(owner, 'new', true), /unreadable/)
  f.saved = '["board"]'
  t.mock.timers.tick(1000)
  await setImmediate()
  assert.deepEqual(f.calls, ['topic_subscribe'])
  await f.topics.stop()
})

await test('failed saves defer on, honor off, and recover without replaying events', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const a = f.owner()
  await f.topics.restore(a)
  f.disk = false
  await assert.rejects(f.topics.change(a, 'board', true), /restart/)
  assert.equal(f.calls.length, 0)
  t.mock.timers.tick(500)
  await setImmediate()
  f.disk = true
  f.online = false
  t.mock.timers.tick(1000)
  await setImmediate()
  f.online = true
  t.mock.timers.tick(2000)
  await setImmediate()
  f.disk = false
  await assert.rejects(f.topics.change(a, 'board', false), /restart/)
  assert.deepEqual(f.calls, ['topic_subscribe', 'topic_subscribe', 'topic_unsubscribe'])
  f.disk = true
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(f.saved, '[]')
  f.online = false
  await assert.rejects(f.topics.change(a, 'board', true), /Retrying Lux subscriptions/)
  await f.topics.stop()
  t.mock.timers.tick(60000)
  await setImmediate()
  assert.equal(f.calls.length, 4)
})
