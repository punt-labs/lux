import { createHash, randomUUID } from 'node:crypto'
import { hostname } from 'node:os'
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args, Hub } from './hub.ts'
import type { Identity } from './listener.ts'

export interface Host {
  verify(id: string, admin: boolean): Promise<string>
  authorize(id: string, operation: string, signal: AbortSignal): Promise<void>
  connect(identity?: Identity): Promise<Hub>
  active?(root: string): Promise<boolean>
}

export class Refusal extends Error {}

class Owner {
  readonly stop = new AbortController()
  readonly generation = randomUUID()
  repo?: string
  // A single in-flight handshake per owner; never serialize a publish behind recv.
  opening?: Promise<Hub>

  async close(): Promise<void> {
    this.stop.abort()
    const hub = await this.opening?.catch(() => undefined)
    await hub?.close()
  }
}

function identity(id: string, repo: string, owner: Owner): Identity {
  const label = createHash('sha256').update(id).update(owner.generation).digest('hex').slice(0, 16)
  return { kind: 'mcp-session', name: `OpenCode ${label}`, host: hostname(), repo, agent: 'opencode' }
}

export class Sessions {
  readonly #host: Host
  readonly #owners = new Map<string, Owner>()
  #closed = false
  #watch?: ReturnType<typeof setTimeout>

  constructor(host: Host) { this.#host = host }

  async remove(id: string): Promise<void> {
    const owner = this.#owners.get(id)
    this.#owners.delete(id)
    await owner?.close()
  }

  // The CLI or another location can withdraw a checkout while an agent is
  // idle or parked in recv. Check only local markers, never consume an event.
  #watchPolicy(): void {
    if (this.#watch || this.#closed || !this.#host.active) return
    const active = this.#host.active
    this.#watch = setTimeout(async () => {
      try {
        const snapshot = [...this.#owners].filter(([, owner]) => owner.opening)
        for (const root of new Set(snapshot.map(([, owner]) => owner.repo))) {
          if (!root || await active(root).catch(() => false)) continue
          await Promise.all(snapshot.map(async ([id, owner]) => {
            if (owner.repo === root && this.#owners.get(id) === owner) await this.remove(id)
          }))
        }
      } finally {
        this.#watch = undefined
        if ([...this.#owners.values()].some(owner => owner.opening)) this.#watchPolicy()
      }
    }, 1000)
    this.#watch.unref()
  }

  async revoke(repo: string): Promise<void> {
    await Promise.all([...this.#owners].filter(([, owner]) => owner.repo === repo)
      .map(([id]) => this.remove(id)))
  }

  async close(): Promise<void> {
    this.#closed = true
    clearTimeout(this.#watch)
    await Promise.all([...this.#owners.keys()].map(id => this.remove(id)))
  }

  async #open(id: string, repo: string, owner: Owner): Promise<Hub> {
    const declaration = identity(id, repo, owner)
    const hub = await this.#host.connect(declaration)
    try {
      owner.stop.signal.throwIfAborted()
      const result = await hub.call('session_identify', declaration, owner.stop.signal)
      if (result.isError) throw new Refusal('Lux could not identify this OpenCode conversation.')
      return hub
    } catch (error) {
      await hub.close()
      throw error
    }
  }

  async call(id: string, name: string, args: Args, cancel: AbortSignal): Promise<CallToolResult> {
    if (this.#closed || !/^ses_[\w-]{1,124}$/.test(id)) throw new Refusal('Inactive OpenCode conversation.')
    cancel.throwIfAborted()
    const owner = this.#owners.get(id) ?? new Owner()
    this.#owners.set(id, owner)
    const signal = AbortSignal.any([cancel, owner.stop.signal])
    const admin = name === 'status' || name === 'enablement'
    const verify = async () => {
      const repo = await this.#host.verify(id, admin)
      signal.throwIfAborted()
      return repo
    }
    const repo = await verify()
    if (owner.repo && owner.repo !== repo) {
      if (this.#owners.get(id) === owner) await this.remove(id)
      throw new Refusal('Checkout changed. Start a fresh Lux session.')
    }
    owner.repo = repo
    if (args.repo != null && args.repo !== repo) throw new Refusal('Lux requires the active checkout.')
    if (name === 'enablement') {
      if ((args.action !== 'enable' && args.action !== 'disable') ||
          (args.scope != null && args.scope !== 'project' && args.scope !== 'local')) {
        throw new Refusal('Expected enable or disable with local or project scope.')
      }
      args = { ...args, scope: args.scope ?? 'local', integration: 'opencode' }
    }
    // frame_end also accepts a global ID from frame_ls. Agents may only
    // close their own local names, even when they can see the shared roster.
    if (name === 'frame_end' && (typeof args.frame_id !== 'string' || args.frame_id.includes('\x1f'))) {
      throw new Refusal('Use a local frame ID belonging to this conversation.')
    }
    if (name === 'callback_register' || name === 'service_register' || args.frame_end_action === 'owner') {
      throw new Refusal('This operation needs an applet with a service listener. For agent menus use menu_set and topic_recv.')
    }
    if (name === 'session_identify') {
      const declaration = identity(id, repo, owner)
      if (Object.entries(args).some(([key, value]) => value != null && value !== Reflect.get(declaration, key))) {
        throw new Refusal('OpenCode manages the Lux identity for this conversation.')
      }
      args = declaration
    }
    const operation = name === 'enablement' ? `enablement ${args.action} ${args.scope ?? 'local'}` : name
    await this.#host.authorize(id, operation, signal)
    if (await verify() !== repo) throw new Refusal('Checkout changed during authorization.')
    if (admin) {
      const hub = await this.#host.connect()
      try {
        if (await verify() !== repo) throw new Refusal('Checkout changed during connection.')
        const result = await hub.call(name, { ...args, repo }, signal)
        if (!result.isError && result.content.some(block => block.type === 'text' &&
          block.text.startsWith('Lux repo integration: off'))) await this.revoke(repo)
        return result
      } finally { await hub.close() }
    }
    try {
      owner.opening ??= this.#open(id, repo, owner)
      this.#watchPolicy()
      const hub = await owner.opening
      if (await verify() !== repo) throw new Refusal('Checkout changed during connection.')
      const result = await hub.call(name, args, signal)
      signal.throwIfAborted()
      return result
    } catch (error) {
      if (signal.aborted) throw error
      if (this.#owners.get(id) === owner) await this.remove(id)
      if (error instanceof Refusal) throw error
      throw new Refusal('Lux connection lost. Delivery is uncertain. Check state before retrying; the next call opens a fresh session. Re-subscribe and recover any lost form explicitly.')
    }
  }
}
