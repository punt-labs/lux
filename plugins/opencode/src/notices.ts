/** Track inbox availability from WebSocket hints without reading queued events. */
import { z } from 'zod'

const frame = z.strictObject({
  kind: z.literal('inbox'),
  revision: z.int().positive(),
  pending: z.boolean(),
})

/** One socket's ordered hints. A reconnect starts a fresh revision sequence. */
export class Notices {
  #revision = 0
  #pending = false
  #changed?: () => void
  #closed = false

  /** Whether the latest hint reports input. False also covers startup and closure. */
  get pending() {
    return this.#pending
  }
  /** Highest accepted revision, or zero before the first hint. */
  get revision() {
    return this.#revision
  }

  /** Replace the observer and synchronously report any backlog seen during setup. */
  arm(changed: () => void) {
    if (this.#closed) {
      return
    }
    this.#changed = changed
    if (this.#pending) {
      changed()
    }
  }

  /** Throw on malformed frames and notify for each newer revision, even if pending stays true. */
  accept(raw: unknown) {
    const next = frame.parse(raw)
    if (this.#closed || next.revision <= this.#revision) {
      return
    }
    this.#revision = next.revision
    this.#pending = next.pending
    this.#changed?.()
  }

  /** Clear pending input, notify if it was set and permanently detach the observer. */
  close() {
    this.#closed = true
    const notify = this.#pending
    this.#pending = false
    if (notify) {
      this.#changed?.()
    }
    this.#changed = undefined
  }
}
