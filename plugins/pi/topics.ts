import { Type } from 'typebox'
import { Value } from 'typebox/value'
import type { PrivateFile } from './preference.ts'
import type { Owner } from './session.ts'

export const topicName = Type.String({ pattern: '^(?!lux\\.)[a-zA-Z0-9_.-]{1,128}$' })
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
      if (on) this.#desired.add(topic)
      else this.#desired.delete(topic)
      this.#dirty = true
      await this.#sync(500)
    })
  }

  async #sync(delay: number): Promise<void> {
    clearTimeout(this.#timer)
    const owner = this.#owner
    if (this.#closed || !owner) return
    try {
      if (this.#unreadable) {
        const topics: unknown = JSON.parse((await this.#file.read()) ?? '[]')
        if (!Value.Check(stored, topics)) throw Error('Invalid Lux topic preferences.')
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
      if (!owner.lost.aborted) {
        for (const topic of new Set([...this.#uncertain, ...this.#live, ...this.#desired])) {
          const on = this.#desired.has(topic)
          if ((!this.#uncertain.has(topic) && on === this.#live.has(topic)) || (on && this.#dirty)) continue
          await owner.authorize()
          owner.lost.throwIfAborted()
          this.#uncertain.add(topic)
          const result = await owner.hub.call(
            on ? 'topic_subscribe' : 'topic_unsubscribe',
            { topic },
            owner.lost,
          )
          if (result.isError) throw Error('Lux subscription refused.')
          this.#uncertain.delete(topic)
          if (on) this.#live.add(topic)
          else this.#live.delete(topic)
        }
      }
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
      throw Error(message)
    }
  }

  stop(): Promise<void> {
    this.#closed = true
    clearTimeout(this.#timer)
    return this.#tail
  }
}
