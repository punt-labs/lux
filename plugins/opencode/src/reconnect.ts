import type { Sidebar } from './rpc.ts'

/** Follow the visible session. Retry connection attempts only, never user operations. */
export class Reconnect {
  #timer?: ReturnType<typeof setTimeout>
  #attempt?: AbortController
  #id?: string
  #delay = 500
  #permission = false
  #disposed = false
  readonly #current: () => string | undefined
  readonly #connect: (id: string, signal: AbortSignal) => Promise<Sidebar>
  readonly #refresh: (id: string) => void

  /** Bind a terminal's active route, connection RPC and local sidebar refresh. */
  constructor(
    current: () => string | undefined,
    connect: (id: string, signal: AbortSignal) => Promise<Sidebar>,
    refresh: (id: string) => void,
  ) {
    this.#current = current
    this.#connect = connect
    this.#refresh = refresh
  }

  /** Cancel timers and invalidate late results on a route change or explicit command. */
  reset() {
    clearTimeout(this.#timer)
    this.#timer = undefined
    this.#attempt?.abort()
    this.#attempt = undefined
    this.#delay = 500
    this.#permission = false
    this.#id = undefined
  }

  /** Start immediately on a new disconnected session. Repeated notices respect backoff. */
  observe(id: string, state: Sidebar): Sidebar {
    if (this.#disposed || this.#current() !== id) {
      return state
    }
    const unavailable = state.status === 'disconnected' || state.status === 'offline'
    if (this.#id !== id || !unavailable) {
      this.reset()
    }
    if (!unavailable) {
      return state
    }
    if (!this.#id) {
      this.#id = id
      void this.#run(id)
    }
    return (this.#attempt || this.#timer) && state.status !== 'offline'
      ? { ...state, status: this.#permission ? 'permission' : 'reconnecting' }
      : state
  }

  #retry(id: string) {
    this.#timer = setTimeout(() => {
      this.#timer = undefined
      void this.#run(id)
    }, this.#delay)
    this.#delay = Math.min(this.#delay * 2, 30000)
  }

  async #run(id: string) {
    if (this.#current() !== id) {
      this.reset()
      return
    }
    const attempt = (this.#attempt = new AbortController())
    try {
      const state = await this.#connect(
        id,
        AbortSignal.any([attempt.signal, AbortSignal.timeout(15000)]),
      )
      if (attempt.signal.aborted) {
        return
      }
      if (state.status === 'permission' || state.status === 'offline') {
        this.#permission = state.status === 'permission'
        this.#retry(id)
        this.#refresh(id)
      } else if (state.status !== 'disconnected') {
        // A second outage can arrive before the first connected render.
        this.#id = undefined
        this.#delay = 500
        this.#permission = false
      }
    } catch {
      if (attempt.signal.aborted) {
        return
      }
      this.#permission = false
      this.#retry(id)
    } finally {
      if (this.#attempt === attempt) {
        this.#attempt = undefined
        if (!this.#timer) {
          this.#refresh(id)
        }
      }
    }
  }

  /** Stop work when the terminal plugin unloads. The saved preference remains. */
  dispose() {
    this.#disposed = true
    this.reset()
  }
}
