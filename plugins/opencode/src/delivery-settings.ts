import { createHash, randomUUID } from 'node:crypto'
import type { Plugin } from '@opencode/plugin'
import { z } from 'zod'

const delivery = z.strictObject({ wake: z.boolean(), topics: z.array(z.string()) })
type Choice = z.infer<typeof delivery>
const record = delivery.extend({ revision: z.uuid().optional() })

/** One OpenCode storage namespace, checkout and conversation. No event data or live grants. */
export class DeliverySettings {
  readonly #storage: Plugin.Context['storage']
  readonly #key: string
  readonly #saved: () => void
  #choice?: Choice
  #revision?: string
  #pending = false
  #timer?: ReturnType<typeof setTimeout>
  #tail = Promise.resolve()
  #closed = false

  /** Resolve storage using the verified worktree, not the project shared by linked worktrees. */
  constructor(storage: Plugin.Context['storage'], root: string, id: string, saved: () => void) {
    this.#storage = storage
    this.#key = createHash('sha256')
      .update(JSON.stringify(['lux-delivery', root, id]))
      .digest('hex')
    this.#saved = saved
  }

  /** Read the last user choice, including an off setting still waiting to be saved. */
  async read(): Promise<Readonly<Choice>> {
    return this.#choice ?? this.refresh()
  }

  /** Re-read before editing or granting delivery. Discard a retry superseded by another run. */
  async refresh(): Promise<Readonly<Choice>> {
    const before = this.#choice
    const raw = await this.#storage.get(this.#key)
    if (this.#choice && before !== this.#choice) {
      return this.#choice
    }
    const stored = raw === undefined ? undefined : record.parse(raw)
    if (!this.#choice || stored?.revision !== this.#revision) {
      this.#choice = stored
        ? { wake: stored.wake, topics: stored.topics }
        : { wake: false, topics: [] }
      this.#revision = stored?.revision
      this.#pending = false
      clearTimeout(this.#timer)
    }
    return this.#choice
  }

  /** Pending choices cannot create grants until the write succeeds. */
  get pending() {
    return this.#pending
  }

  /** Serialize edits so a toggle follows the previous choice even during a failed write. */
  edit(change: (current: Readonly<Choice>) => Choice) {
    const result = this.#tail.then(async () => {
      const next = change(await this.refresh())
      clearTimeout(this.#timer)
      this.#choice = next
      this.#pending = true
      await this.#write(next, 500)
      return next
    })
    this.#tail = result.then(
      () => undefined,
      () => undefined,
    )
    return result
  }

  async #write(choice: Choice, delay: number): Promise<void> {
    if (this.#closed || choice !== this.#choice) {
      throw Error('Lux delivery settings closed or superseded.')
    }
    try {
      if (delay > 500 && choice !== (await this.refresh())) {
        return
      }
      const revision = randomUUID()
      await this.#storage.set(this.#key, { ...choice, revision })
      this.#revision = revision
    } catch (error) {
      if (!this.#closed) {
        this.#timer = setTimeout(() => {
          this.#tail = this.#tail
            .then(async () => {
              if (choice === this.#choice) {
                await this.#write(choice, Math.min(delay * 2, 30000))
                if (!this.#closed) {
                  this.#saved()
                }
              }
            })
            .catch(() => console.warn('Lux is retrying the delivery settings save.'))
        }, delay)
        this.#timer.unref()
      }
      throw error
    }
    this.#pending = false
  }

  /** Stop retries when the plugin unloads. */
  close() {
    this.#closed = true
    clearTimeout(this.#timer)
  }
}
