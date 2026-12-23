import { z } from 'zod'

const frame = z.strictObject({ kind: z.literal('inbox'), revision: z.int().positive(), pending: z.boolean() })

// Revisions belong to exactly one WebSocket. A new socket starts with no
// knowledge of the queue, and the Hub samples any backlog after its handshake.
export class Notices {
  #revision = 0
  #pending = false
  #changed?: () => void
  #closed = false

  get pending() { return this.#pending }
  get revision() { return this.#revision }

  arm(changed: () => void) {
    if (this.#closed) return
    this.#changed = changed
    if (this.#pending) changed()
  }

  accept(raw: unknown) {
    const next = frame.parse(raw)
    if (this.#closed || next.revision <= this.#revision) return
    this.#revision = next.revision
    this.#pending = next.pending
    this.#changed?.()
  }

  close() {
    this.#closed = true
    const notify = this.#pending
    this.#pending = false
    if (notify) this.#changed?.()
    this.#changed = undefined
  }
}
