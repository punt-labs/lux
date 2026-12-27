import { createHash, randomUUID } from 'node:crypto'
import type { Plugin } from '@opencode/plugin'
import { z } from 'zod'

const delivery = z.strictObject({ wake: z.boolean(), topics: z.array(z.string()) })
type Choice = z.infer<typeof delivery>
let lastRevision = 0

/** One OpenCode storage namespace, checkout and conversation. No event data or live grants. */
export class DeliverySettings {
  readonly #storage: Plugin.Context['storage']
  readonly #key: string
  readonly #saved: () => void
  #choice?: Choice
  #revision?: string
  #next?: string
  #pending = false
  #timer?: ReturnType<typeof setTimeout>
  #tail = Promise.resolve()
  #closed = false
  readonly #denied = new Set<string>()
  #consent: symbol | undefined = Symbol()

  /** Only a confirmed user choice can satisfy an ask. An unsaved off wins immediately. */
  get wakeConsent() {
    return !this.#closed && !this.#pending && this.#choice?.wake ? this.#consent : undefined
  }

  /** Stop answering permission requests before any asynchronous off work. */
  revoke() {
    this.#consent = undefined
    this.#denied.clear()
  }

  /** A new explicit on supersedes even a revoke that never reached storage. */
  requestWake() {
    this.#consent ??= Symbol()
  }

  /** Whether an explicit rule blocked a delivery operation for this owner. */
  get blocked() {
    return this.#denied.size > 0
  }

  /** Keep policy refusals separate from stored intent and transient transport errors. */
  decision(operation: string, denied: boolean) {
    const before = this.blocked
    if (denied) {
      this.#denied.add(operation)
    } else {
      this.#denied.delete(operation)
    }
    if (before !== this.blocked) {
      this.#changed()
    }
  }
  readonly #changed: () => void

  /** Resolve storage using the verified worktree, not the project shared by linked worktrees. */
  constructor(
    storage: Plugin.Context['storage'],
    root: string,
    id: string,
    saved: () => void,
    changed: () => void = () => undefined,
  ) {
    this.#changed = changed
    this.#storage = storage
    this.#key =
      createHash('sha256')
        .update(JSON.stringify(['lux-delivery', root, id]))
        .digest('hex') + '-'
    this.#saved = saved
  }

  /** Read the last user choice, including an off setting still waiting to be saved. */
  async read(): Promise<Readonly<Choice>> {
    return this.#choice ?? this.refresh()
  }

  /** Re-read before editing or granting delivery. Discard a retry superseded by another run. */
  async refresh(): Promise<Readonly<Choice>> {
    const before = this.#choice
    const entries = []
    let after: string | undefined
    do {
      const page = await this.#storage.scan({ prefix: this.#key, after })
      entries.push(...page.entries)
      after = page.next
    } while (after)
    entries.sort((a, b) => a.key.localeCompare(b.key))
    const latest = entries.pop()
    if (this.#choice && before !== this.#choice) {
      return this.#choice
    }
    if (!this.#choice || latest?.key !== this.#revision) {
      const choice = latest ? delivery.parse(latest.value) : { wake: false, topics: [] }
      // Reading an older on must never undo an off that is still being saved.
      if (this.#consent && choice.wake !== this.#choice?.wake) {
        this.#consent = Symbol()
        this.#denied.clear()
      }
      this.#choice = choice
      this.#revision = latest?.key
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
      if (next.wake !== this.#choice?.wake) {
        this.#consent = Symbol()
        this.#denied.clear()
      }
      clearTimeout(this.#timer)
      this.#choice = next
      // Assign order before starting I/O. Concurrent plugin runs must never
      // overwrite each other's records when a superseded write completes late.
      const previous = Number(this.#revision?.slice(this.#key.length, this.#key.length + 16) ?? 0)
      lastRevision = Math.max(
        lastRevision + 1,
        previous + 1,
        Math.floor((performance.timeOrigin + performance.now()) * 1000),
      )
      this.#next = this.#key + String(lastRevision).padStart(16, '0') + '-' + randomUUID()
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
    if (this.#closed || choice !== this.#choice || !this.#next) {
      throw Error('Lux delivery settings closed or superseded.')
    }
    try {
      if (delay > 500 && choice !== (await this.refresh())) {
        return
      }
      const previous = this.#revision
      const revision = this.#next
      await this.#storage.set(revision, choice)
      this.#revision = revision
      await this.refresh()
      // Prune only the exact predecessor. A concurrent writer owns its own key.
      const stale = this.#revision === revision ? previous : revision
      if (stale) {
        await this.#storage
          .remove(stale)
          .catch(() => console.warn('Lux could not retire an older delivery preference.'))
      }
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
