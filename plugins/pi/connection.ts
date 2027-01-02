/** The listener owns the lease. HTTP success alone does not prove ownership. */
export interface Lease {
  readonly lost: AbortSignal
  close(): Promise<void>
}

interface Host<T extends Lease> {
  stop?(): Promise<void>
  read(): Promise<boolean>
  save(on: boolean): Promise<void>
  open(signal: AbortSignal): Promise<T>
  report(message: string): void
}

/** Policy refusals need a new user decision, not an automatic retry. */
export class CheckoutRefusal extends Error {}

type Step = 'read' | 'enable' | 'disable' | 'connect'

/** One Pi conversation. Retry establishment, never a user's tool invocation. */
export class Connection<T extends Lease> {
  readonly #host: Host<T>
  #owner = new AbortController()
  #lease?: T
  #retry?: ReturnType<typeof setTimeout>
  #writes = Promise.resolve()
  #closing = Promise.resolve()
  #startup?: Promise<void>
  #shutdown = false

  constructor(host: Host<T>) {
    this.#host = host
  }

  get current(): T | undefined {
    return this.#lease
  }

  restore(): Promise<void> {
    this.#startup ??= this.#drive('read', this.#owner.signal)
    return this.#startup
  }

  async choose(on: boolean): Promise<void> {
    if (on && this.#lease) return this.#host.report('Lux already connected.')
    this.#cancel()
    this.#owner = new AbortController()
    await this.#drive(on ? 'enable' : 'disable', this.#owner.signal)
  }

  /** Invalidate pending work before releasing resources. Shutdown preserves the choice. */
  async stop(): Promise<void> {
    this.#shutdown = true
    this.#cancel()
    await Promise.all([this.#writes, this.#closing, this.#host.stop?.()])
  }

  #cancel(): void {
    this.#owner.abort()
    clearTimeout(this.#retry)
    if (this.#lease) this.#release(this.#lease)
  }

  #release(lease: T): void {
    if (lease === this.#lease) this.#lease = undefined
    const closing = this.#close(lease)
    this.#closing = Promise.all([this.#closing, closing]).then((): void => undefined)
  }

  async #close(lease: T): Promise<void> {
    let timer: ReturnType<typeof setTimeout> | undefined
    try {
      const deadline = Promise.withResolvers<never>()
      timer = setTimeout(deadline.reject, 3000, Error('Lux cleanup timed out'))
      await Promise.race([lease.close(), deadline.promise])
    } catch {
      this.#host.report('Lux could not confirm cleanup. The previous Hub lease will expire.')
    } finally {
      clearTimeout(timer)
    }
  }

  #later(step: Step, signal: AbortSignal, delay: number): void {
    this.#retry = setTimeout((): void => {
      void this.#drive(step, signal, Math.min(30000, delay * 2))
    }, delay)
    this.#retry.unref()
  }

  async #drive(step: Step, signal: AbortSignal, delay: number = 500): Promise<void> {
    try {
      if (step === 'read') {
        if (!(await this.#host.read())) return
      } else if (step !== 'connect') {
        // Even a slow old save must finish before a newer choice can reach disk.
        const write = this.#writes.then((): Promise<void> => this.#host.save(step === 'enable'))
        this.#writes = write.catch((): undefined => undefined)
        await write
        if (step === 'disable') {
          await this.#closing
          if (!signal.aborted) this.#host.report('Lux disconnected.')
          return
        }
      }
      if (signal.aborted) return
      step = 'connect'
      const lease = await this.#host.open(signal)
      if (signal.aborted || lease.lost.aborted) {
        this.#release(lease)
        if (signal.aborted) return
        throw Error('Lux listener lost before readiness')
      }
      this.#lease = lease
      lease.lost.addEventListener(
        'abort',
        (): void => {
          this.#release(lease)
          this.#host.report('Lux connection lost. Reconnecting.')
          this.#later('connect', signal, 500)
        },
        { once: true, signal },
      )
      this.#host.report('Lux connected.')
    } catch (error) {
      if (this.#shutdown && signal === this.#owner.signal && (step === 'enable' || step === 'disable')) {
        this.#host.report('Lux connection setting was not saved. A restart may restore the earlier choice.')
      }
      if (signal.aborted) return
      if (error instanceof CheckoutRefusal) {
        this.#host.report(error.message)
        return
      }
      this.#later(step, signal, delay)
      this.#host.report(
        step === 'connect'
          ? 'Lux unavailable. Retrying the connection.'
          : 'Lux preference unavailable. Retrying; a restart may restore the earlier choice.',
      )
    }
  }
}
