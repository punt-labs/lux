import { Type } from 'typebox'
import { Value } from 'typebox/value'
import type { PrivateFile } from './preference.ts'
import type { Owner } from './session.ts'

// Strict model APIs reject lookaround in any registered tool, even on unrelated turns.
export const topicName = Type.String({
  pattern: '^[a-zA-Z0-9_.-]{1,128}$',
  description: 'Prefix lux. is reserved.',
})

export function reservedTopic(topic: string): boolean {
  return topic.startsWith('lux.')
}

const stored = Type.Array(topicName, { uniqueItems: true })

/** Only subscription intent survives a socket. Never persist or replay an event. */
export class Topics {
  readonly #file: Pick<PrivateFile, 'read' | 'save'>
  readonly #report: (message: string) => void
  #desired = new Set<string>()
  #live = new Set<string>()
  #uncertain = new Set<string>()
  #owner?: Owner
  #dirty = false
  #unreadable = false
  #timer?: ReturnType<typeof setTimeout>
  #tail = Promise.resolve()
  #closed = false

  constructor(file: Pick<PrivateFile, 'read' | 'save'>, report: (message: string) => void) {
    this.#file = file
    this.#report = report
  }

  #serialize(action: () => Promise<void>): Promise<void> {
    const work = this.#tail.then(action)
    this.#tail = work.catch((): undefined => undefined)
    return work
  }

  restore(owner: Owner): Promise<void> {
    return this.#serialize(async (): Promise<void> => {
      owner.lost.throwIfAborted()
      this.#owner = owner
      this.#live.clear()
      this.#uncertain.clear()
      this.#unreadable = !this.#dirty
      // Delivery recovery must not take down a healthy scene connection.
      await this.#sync(500).catch((): undefined => undefined)
    })
  }

  change(owner: Owner, topic: string, on: boolean, signal: AbortSignal = owner.lost): Promise<void> {
    return this.#serialize(async (): Promise<void> => {
      signal.throwIfAborted()
      if (owner !== this.#owner) throw Error('Lux owner changed.')
      if (this.#unreadable) throw Error('Lux topic preferences unreadable. Retrying.')
      const previous = this.#desired.has(topic)
      this.#set(topic, on)
      try {
        await this.#sync(500, signal, topic)
        signal.throwIfAborted()
      } catch (error) {
        if (owner.lost.aborted && !this.#dirty) {
          throw Error('Lux subscription choice saved. It will be applied on reconnect.')
        }
        if (signal.aborted && !owner.lost.aborted) {
          // The atomic save may already have landed. Restore the previous choice
          // before letting a later command run; reconcile any uncertain reply.
          this.#set(topic, previous)
          await this.#sync(500).catch((): undefined => undefined)
          signal.throwIfAborted()
        }
        throw error
      }
    })
  }

  /** An unconfirmed unsubscribe may still be receiving events. */
  mayReceive(topic: string): boolean {
    return this.#desired.has(topic) || this.#live.has(topic) || this.#uncertain.has(topic)
  }

  #set(topic: string, on: boolean): void {
    if (on) this.#desired.add(topic)
    else this.#desired.delete(topic)
    this.#dirty = true
  }

  async #reconcile(owner: Owner, signal: AbortSignal): Promise<void> {
    const topics = new Set([...this.#uncertain, ...this.#live, ...this.#desired])
    for (const on of [false, true]) {
      for (const topic of topics) {
        if (this.#desired.has(topic) !== on || (on && this.#dirty)) continue
        if (!this.#uncertain.has(topic) && this.#live.has(topic) === on) continue
        signal.throwIfAborted()
        await owner.authorize()
        signal.throwIfAborted()
        this.#uncertain.add(topic)
        const result = await owner.hub
          .call(on ? 'topic_subscribe' : 'topic_unsubscribe', { topic }, signal)
          .catch((): undefined => undefined)
        signal.throwIfAborted()
        if (!result || result.isError) continue
        this.#uncertain.delete(topic)
        if (on) this.#live.add(topic)
        else this.#live.delete(topic)
      }
    }
  }

  async #sync(delay: number, signal?: AbortSignal, requested?: string): Promise<void> {
    clearTimeout(this.#timer)
    const owner = this.#owner
    if (this.#closed || !owner) return
    try {
      if (this.#unreadable) {
        const topics: unknown = JSON.parse((await this.#file.read()) ?? '[]')
        if (!Value.Check(stored, topics) || topics.some(reservedTopic))
          throw Error('Invalid Lux topic preferences.')
        this.#desired = new Set(topics)
        this.#unreadable = false
      }
      // Stop unwanted delivery even if writing the new preferences fails.
      const pending = this.#dirty
        ? this.#file.save(JSON.stringify([...this.#desired])).then(
            (): boolean => true,
            (): boolean => false,
          )
        : Promise.resolve(true)
      this.#dirty = !(await pending)
      if (!owner.lost.aborted) await this.#reconcile(owner, signal ?? owner.lost)
      if (this.#uncertain.size) throw Error('Pending Lux subscriptions.')
      if (this.#dirty) throw Error('Subscription save failed.')
    } catch {
      const message = this.#unreadable
        ? 'Invalid or unreadable Lux topic preferences. Retrying.'
        : this.#dirty
          ? 'Retrying Lux subscription save; restart may restore the earlier choice.'
          : 'Retrying Lux subscriptions.'
      if (!this.#closed && (this.#dirty || !owner.lost.aborted)) {
        if (delay === 500) this.#report(message)
        this.#timer = setTimeout((): void => {
          void this.#serialize((): Promise<void> => this.#sync(Math.min(delay * 2, 30000))).catch(
            (): undefined => undefined,
          )
        }, delay)
        this.#timer.unref()
      }
      if (
        requested &&
        !this.#dirty &&
        !this.#uncertain.has(requested) &&
        this.#live.has(requested) === this.#desired.has(requested)
      )
        return
      throw Error(message)
    }
  }

  stop(): Promise<void> {
    this.#closed = true
    clearTimeout(this.#timer)
    return this.#tail
  }
}
