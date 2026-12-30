import assert from 'node:assert/strict'
import { setImmediate } from 'node:timers/promises'
import test, { type TestContext } from 'node:test'
import { Notices } from '../opencode/src/notices.ts'
import { CheckoutRefusal } from './connection.ts'
import { Wake } from './wake.ts'

class Fixture {
  consent = false
  busy = false
  blocked = false
  notices = new Notices()
  readonly stop = new AbortController()
  readonly messages: string[] = []
  readonly warnings: string[] = []
  readonly owner = {
    lost: this.stop.signal,
    authorize: async (): Promise<void> => undefined,
    hub: { notices: this.notices, checkpoint: async (): Promise<number> => this.notices.revision },
  }
  read = async (): Promise<boolean> => this.consent
  save = async (on: boolean): Promise<void> => {
    this.consent = on
  }
  idle = (): boolean => !this.busy
  send = (text: string): void => {
    this.messages.push(text)
    if (this.blocked) throw Error('uncertain')
  }
  report = (message: string): void => {
    this.warnings.push(message)
  }
  event(pending: boolean = true): void {
    this.notices.accept({ kind: 'inbox', revision: this.notices.revision + 1, pending })
  }
}

await test('toggle waits for saved intent and never guesses on a failed read or shutdown', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const gate = Promise.withResolvers<boolean>()
  f.read = (): Promise<boolean> => gate.promise
  const wake = new Wake(f)
  const change = wake.toggle()
  gate.resolve(true)
  await change
  assert.equal(f.consent, false)
  await wake.stop()
  await wake.toggle()
  assert.equal(f.consent, false)
  f.read = async (): Promise<never> => {
    throw Error('unavailable')
  }
  const unknown = new Wake(f)
  await unknown.toggle()
  assert.equal(f.consent, false)
  assert.match(f.warnings.at(-1) ?? '', /unknown/)
  await unknown.stop()
})

await test('an explicit off supersedes a toggle waiting for its initial read', async (): Promise<void> => {
  const f = new Fixture()
  const gate = Promise.withResolvers<boolean>()
  f.read = (): Promise<boolean> => gate.promise
  const wake = new Wake(f)
  const toggle = wake.toggle()
  await setImmediate()
  const off = wake.choose(false)
  gate.resolve(true)
  await Promise.all([toggle, off])
  assert.equal(f.consent, false)
  assert.equal(wake.status, 'off')
  f.read = async (): Promise<boolean> => f.consent
  await wake.attach(f.owner)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 0)
  await wake.stop()
})

for (const fresh of [true, false])
  await test(`interrupt uses the Hub revision for a delayed hint (fresh=${fresh})`, async (): Promise<void> => {
    const f = new Fixture()
    f.consent = true
    const wake = new Wake(f)
    await wake.attach(f.owner)
    f.event()
    await setImmediate()
    assert.equal(f.messages.length, 1)
    const gate = Promise.withResolvers<number>()
    f.owner.hub.checkpoint = (): Promise<number> => gate.promise
    wake.settled(true)
    await setImmediate()
    const before = f.notices.revision
    f.event()
    gate.resolve(fresh ? before : f.notices.revision)
    f.owner.hub.checkpoint = async (): Promise<number> => f.notices.revision
    await setImmediate()
    assert.equal(f.messages.length, fresh ? 2 : 1)
    await wake.stop()
  })

await test('off by default, fresh checkpoint, one fixed notice per burst', async (): Promise<void> => {
  const f = new Fixture()
  const w = new Wake(f)
  await w.attach(f.owner)
  f.event()
  await w.choose(true)
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  assert.match(f.messages.join(''), /lux_topic_recv/)
  assert.equal(f.notices.pending, true)
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.choose(false)
  assert.equal(f.consent, false)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

for (const aborted of [true, false])
  await test(`settlement (aborted=${aborted}) checkpoints an unread burst so the next publication can wake`, async (): Promise<void> => {
    const f = new Fixture()
    f.consent = true
    const wake = new Wake(f)
    let armed = false
    f.owner.hub.checkpoint = async (): Promise<number> => {
      armed = f.notices.pending
      return f.notices.revision
    }
    await wake.attach(f.owner)
    f.event()
    await setImmediate()
    wake.settled(aborted)
    await setImmediate()
    assert.equal(f.messages.length, 1)
    assert.ok(armed)
    f.event()
    await setImmediate()
    assert.equal(f.messages.length, 2)
    await wake.stop()
  })

await test('the next publication edge is armed before submitting a turn, not after settlement', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  const gate = Promise.withResolvers<number>()
  f.owner.hub.checkpoint = (): Promise<number> => gate.promise
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 0, 'wait for the Hub to rearm the nonempty inbox')
  gate.resolve(1)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  f.owner.hub.checkpoint = async (): Promise<number> => f.notices.revision
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1, 'defer the new edge while the turn is outstanding')
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 2)
  await w.stop()
})

await test('a checkpoint overtaking the drain notification cannot bill a stale turn', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  const checkpoint = f.owner.hub.checkpoint
  f.owner.hub.checkpoint = async (): Promise<number> => 2
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.event(false)
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.owner.hub.checkpoint = checkpoint
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

await test('a drain and new input during reauthorization wake only for the remaining burst', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  const gate = Promise.withResolvers<void>()
  let authorizations = 0
  f.owner.authorize = async (): Promise<void> => {
    if (++authorizations === 2) await gate.promise
  }
  f.event()
  await setImmediate()
  assert.equal(authorizations, 2)
  f.event(false)
  f.event()
  gate.resolve()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 1, 'an unread event must not bill twice')
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 2, 'the next publication is still armed')
  await w.stop()
})

await test('recheck checkout authority after waiting for the Hub', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  const gate = Promise.withResolvers<number>()
  f.owner.hub.checkpoint = (): Promise<number> => gate.promise
  f.event()
  await setImmediate()
  f.owner.authorize = async (): Promise<never> => {
    f.stop.abort()
    throw Error('checkout changed')
  }
  gate.resolve(1)
  await setImmediate()
  assert.equal(f.messages.length, 0)
  assert.equal(f.stop.signal.aborted, true)
  await w.stop()
})

await test('retry a lost rearm response without swallowing pending input', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  const checkpoint = f.owner.hub.checkpoint
  f.owner.hub.checkpoint = async (): Promise<never> => {
    throw Error('lost response')
  }
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.event()
  f.owner.hub.checkpoint = checkpoint
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

await test('idle delivery honors interrupt, drained input and lost ownership', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  f.busy = true
  f.event()
  w.settled(true)
  f.busy = false
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.busy = true
  f.event()
  f.event(false)
  f.busy = false
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.busy = true
  f.event()
  f.busy = false
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  f.stop.abort()
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

await test('a stale authorization cannot submit a turn after off, even if saving fails', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const w = new Wake(f)
  await w.attach(f.owner)
  await w.choose(true)
  const gate = Promise.withResolvers<void>()
  f.owner.authorize = (): Promise<void> => gate.promise
  f.event()
  const save = f.save
  f.save = async (): Promise<never> => {
    throw Error('disk')
  }
  await w.choose(false)
  gate.resolve()
  await setImmediate()
  assert.equal(f.messages.length, 0)
  assert.match(f.warnings.join(' '), /restart/)
  assert.equal(w.status, 'off')
  assert.equal(w.unsaved, true)
  f.save = save
  t.mock.timers.tick(500)
  await setImmediate()
  assert.equal(f.consent, false)
  assert.equal(w.unsaved, false)
  await w.stop()
})

await test('wake stays on while disconnected or on a Hub without checkpoints', async (): Promise<void> => {
  const f = new Fixture()
  const w = new Wake(f)
  await w.choose(true)
  assert.equal(w.status, 'on')
  assert.match(f.warnings.join(' '), /disconnected/)
  await w.attach({ ...f.owner, hub: {} })
  assert.equal(w.status, 'on')
  assert.match(f.warnings.join(' '), /lacks notifications/)
  await w.stop()
})

await test('reconnecting while off is unsaved must not restore an earlier grant', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  await w.attach(f.owner)
  f.save = async (): Promise<never> => {
    throw Error('disk')
  }
  await w.choose(false)
  await w.attach(f.owner)
  f.event()
  await setImmediate()
  await w.stop()
  assert.equal(f.messages.length, 0)
})

await test('shutdown drains an accepted revocation behind an in-flight checkpoint', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  const checkpoint = Promise.withResolvers<number>()
  f.owner.hub.checkpoint = (): Promise<number> => checkpoint.promise
  const starting = w.attach(f.owner)
  await setImmediate()
  const disabling = w.choose(false)
  const stopping = w.stop()
  checkpoint.resolve(0)
  await Promise.all([starting, disabling, stopping])
  assert.equal(f.consent, false)
  const next = new Wake(f)
  await next.attach(f.owner)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 0)
  await next.stop()
})

await test('an interrupted burst cannot be revived by a late checkpoint', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  const checkpoint = Promise.withResolvers<number>()
  f.owner.hub.checkpoint = (): Promise<number> => checkpoint.promise
  const starting = w.attach(f.owner)
  await setImmediate()
  f.event()
  w.settled(true)
  checkpoint.resolve(0)
  await starting
  await setImmediate()
  assert.equal(f.messages.length, 0)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

await test('a checkout refusal requires a fresh explicit decision', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  const w = new Wake(f)
  const save = f.save
  f.save = async (): Promise<never> => {
    throw new CheckoutRefusal('Checkout changed')
  }
  await w.choose(true)
  f.save = save
  t.mock.timers.tick(1000)
  await setImmediate()
  await w.attach(f.owner)
  assert.equal(f.consent, false)
  assert.match(f.warnings.join(' '), /Checkout changed/)
  await w.stop()
})

await test('unsaved shutdown choice warns instead of silently claiming success', async (): Promise<void> => {
  const f = new Fixture()
  const w = new Wake(f)
  f.save = async (): Promise<never> => {
    throw Error('disk')
  }
  await Promise.all([w.choose(false), w.stop()])
  assert.match(f.warnings.join(' '), /not saved/)
})

await test('checkpoint outage retries with a new boundary and no backlog turn', async (t: TestContext): Promise<void> => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = new Fixture()
  f.consent = true
  const w = new Wake(f)
  const checkpoint = f.owner.hub.checkpoint
  f.owner.hub.checkpoint = async (): Promise<never> => {
    throw Error('unavailable')
  }
  await w.attach(f.owner)
  f.event()
  f.owner.hub.checkpoint = checkpoint
  t.mock.timers.tick(500)
  await setImmediate()
  assert.match(f.warnings.join(' '), /retrying the checkpoint/)
  assert.equal(f.messages.length, 0)
  f.event()
  await setImmediate()
  assert.equal(f.messages.length, 1)
  await w.stop()
})

await test('an uncertain submission never starts a second turn', async (): Promise<void> => {
  const f = new Fixture()
  f.consent = true
  f.blocked = true
  const w = new Wake(f)
  await w.attach(f.owner)
  f.event()
  await setImmediate()
  w.settled(false)
  await setImmediate()
  assert.equal(f.messages.length, 1)
  assert.match(f.warnings.join(' '), /uncertain/)
  await w.stop()
})
