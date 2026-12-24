import type { Plugin } from '@opencode/plugin'

type Change = { value: boolean; timer?: ReturnType<typeof setTimeout> }

/** Keep an unsaved off choice effective. A later command supersedes older retries. */
export class ConnectionSettings {
  readonly #storage: Plugin.Context['storage']
  readonly #pending = new Map<string, Change>()
  #writes = Promise.resolve()

  /** Stop retrying writes when the owning server plugin is unloaded. */
  constructor(storage: Plugin.Context['storage'], stop?: AbortSignal) {
    this.#storage = storage
    stop?.addEventListener(
      'abort',
      () => {
        for (const item of this.#pending.values()) {
          clearTimeout(item.timer)
        }
        this.#pending.clear()
      },
      { once: true },
    )
  }

  /** Never start a connection from an unsaved on choice or an unreadable setting. */
  async read(key: string) {
    const pending = this.#pending.get(key)
    if (pending?.value) {
      throw Error('Lux is retrying the connection preference save.')
    }
    if (pending) {
      return false
    }
    const value = await this.#storage.get(key)
    if (value !== undefined && typeof value !== 'boolean') {
      throw Error('Invalid Lux connection preference.')
    }
    return value
  }

  /** Serialize writes so a late completion cannot undo the most recent command. */
  save(key: string, value: boolean) {
    clearTimeout(this.#pending.get(key)?.timer)
    const change: Change = { value }
    this.#pending.set(key, change)
    return this.#write(key, change, 500)
  }

  #write(key: string, change: Change, delay: number): Promise<void> {
    const write = this.#writes.then(async () => {
      if (this.#pending.get(key) !== change) {
        return
      }
      await this.#storage.set(key, change.value)
      if (this.#pending.get(key) === change) {
        this.#pending.delete(key)
      }
    })
    this.#writes = write.catch(() => {
      if (this.#pending.get(key) !== change) {
        return
      }
      change.timer = setTimeout(() => {
        void this.#write(key, change, Math.min(delay * 2, 30000))
      }, delay)
      change.timer.unref()
    })
    return write
  }
}
