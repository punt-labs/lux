import { createHash, randomUUID } from 'node:crypto'
import { hostname } from 'node:os'
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args, Hub } from './hub.ts'
import type { Identity } from './listener.ts'

export interface Host {
  verify(id: string, admin: boolean): Promise<string>
  authorize(id: string, operation: string, signal: AbortSignal, manager: boolean): Promise<void>
  connect(identity?: Identity): Promise<Hub>
  active?(root: string): Promise<boolean>
  monitor?(root: string, revoke: () => void): () => void
}

export class Refusal extends Error {}
class ActivationPending extends Refusal {}

class Owner {
  readonly stop = new AbortController()
  readonly generation = randomUUID()
  repo?: string
  approvals = 0
  waiting = 0
  established = false
  connectionID?: string
  unwatch?: () => void
  get active() { return this.approvals > 0 || this.opening !== undefined }
  // A single in-flight handshake per owner; never serialize a publish behind recv.
  opening?: Promise<Hub>

  async close(): Promise<void> {
    this.unwatch?.()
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
  readonly #admin = new Map<string, Owner>()
  readonly #changing = new Set<string>()
  #closed = false
  #watch?: ReturnType<typeof setTimeout>

  constructor(host: Host) { this.#host = host }

  connection(id: string): string | undefined {
    return this.#owners.get(id)?.connectionID
  }

  label(id: string): string | undefined {
    const owner = this.#owners.get(id)
    return owner?.established && owner.repo ? identity(id, owner.repo, owner).name : undefined
  }

  async remove(id: string): Promise<void> {
    await Promise.all([this.#retire(this.#owners, id), this.#retire(this.#admin, id)])
  }

  async #retire(map: Map<string, Owner>, id: string): Promise<void> {
    const owner = map.get(id)
    map.delete(id)
    await owner?.close()
  }

  // The CLI or another location can withdraw a checkout while an agent is
  // idle or parked in recv. Check only local markers, never consume an event.
  #watchPolicy(): void {
    if (this.#watch || this.#closed || !this.#host.active) return
    const active = this.#host.active
    this.#watch = setTimeout(async () => {
      try {
        const snapshot = [...this.#owners].filter(([, owner]) => owner.active)
        for (const root of new Set(snapshot.map(([, owner]) => owner.repo))) {
          if (!root || await active(root).catch(() => false)) continue
          await this.#revoke(root, snapshot)
        }
      } finally {
        this.#watch = undefined
        if ([...this.#owners.values()].some(owner => owner.active)) this.#watchPolicy()
      }
    }, 1000)
    this.#watch.unref()
  }

  async #revoke(repo: string, snapshot: [string, Owner][]): Promise<void> {
    await Promise.all(snapshot.map(async ([id, owner]) => {
      if (owner.repo === repo && this.#owners.get(id) === owner) await this.#retire(this.#owners, id)
    }))
  }

  async close(): Promise<void> {
    this.#closed = true
    clearTimeout(this.#watch)
    await Promise.all([...new Set([...this.#owners.keys(), ...this.#admin.keys()])].map(id => this.remove(id)))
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

  async call(id: string, name: string, args: Args, cancel: AbortSignal, manager = false): Promise<CallToolResult> {
    if (this.#closed || !/^ses_[\w-]{1,124}$/.test(id)) throw new Refusal('Inactive OpenCode conversation.')
    cancel.throwIfAborted()
    const admin = name === 'status' || name === 'enablement'
    const map = admin ? this.#admin : this.#owners
    const owner = map.get(id) ?? new Owner()
    map.set(id, owner)
    const signal = AbortSignal.any([cancel, owner.stop.signal])
    const verify = async () => {
      const repo = await this.#host.verify(id, admin)
      signal.throwIfAborted()
      if (!admin && this.#changing.has(repo)) throw new ActivationPending('Lux activation is changing. Check /lux/status.')
      return repo
    }
    const repo = await verify()
    if (owner.repo && owner.repo !== repo) {
      if (map.get(id) === owner) await this.#retire(map, id)
      throw new Refusal('Checkout changed. Start a fresh Lux session.')
    }
    owner.repo = repo
    if (args.repo != null && args.repo !== repo) throw new Refusal('Lux requires the active checkout.')
    if (name === 'enablement') {
      if (args.clear_opt_out || args.opt_out) throw new Refusal('Change project opt-out policy explicitly with the Lux CLI.')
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
    if (!admin) {
      owner.unwatch ??= this.#host.monitor?.(repo, () => {
        if (map.get(id) === owner) void this.#retire(map, id).catch(() => console.warn('Lux: checkout cleanup failed.'))
      })
      owner.approvals++
      this.#watchPolicy()
    }
    try {
      await this.#host.authorize(id, operation, signal, manager)
      if (!admin && await verify() !== repo) throw new Refusal('Checkout changed during authorization.')
    } catch (error) {
      if (!owner.opening && owner.approvals === 1) {
        owner.unwatch?.()
        owner.unwatch = undefined
      }
      throw error
    } finally {
      if (!admin) owner.approvals--
    }
    if (admin) {
      const changing = name === 'enablement'
      if (changing) {
        if (this.#changing.has(repo)) throw new Refusal('Lux activation is already changing.')
        this.#changing.add(repo)
      }
      let hub: Hub | undefined
      try {
        if (await verify() !== repo) throw new Refusal('Checkout changed during authorization.')
        hub = await this.#host.connect()
        if (await verify() !== repo) throw new Refusal('Checkout changed during connection.')
        const before = [...this.#owners]
        const result = await hub.call(name, { ...args, repo }, signal)
        if (name === 'enablement' && args.action === 'disable' && !result.isError &&
            result.content.some(block => block.type === 'text' && block.text.startsWith('Lux repo integration: off')) &&
            !await this.#host.active?.(repo)) await this.#revoke(repo, before)
        return result
      } finally {
        if (changing) this.#changing.delete(repo)
        await hub?.close()
      }
    }
    owner.waiting++
    const abandon = () => {
      owner.waiting--
      if (!owner.established && !owner.waiting && map.get(id) === owner) {
        void this.#retire(map, id).catch(() => console.warn('Lux: abandoned handshake cleanup failed.'))
      }
    }
    cancel.addEventListener('abort', abandon, { once: true })
    try {
      owner.opening ??= this.#open(id, repo, owner).catch(error => {
        // An aborted waiter may already have gone away. Never cache a failed
        // handshake, even if all callers were cancelled while it was opening.
        if (this.#owners.get(id) === owner) this.#owners.delete(id)
        owner.unwatch?.()
        owner.stop.abort()
        throw error
      })
      this.#watchPolicy()
      const hub = await owner.opening
      if (await verify() !== repo) throw new Refusal('Checkout changed during connection.')
      signal.throwIfAborted()
      owner.established = true
      owner.connectionID = hub.connectionID
      const result = await hub.call(name, args, signal)
      signal.throwIfAborted()
      return result
    } catch (error) {
      // A policy edit in flight pauses dispatch. Only actual revocation
      // should tear down an established owner and its form subscriptions.
      if (signal.aborted || (error instanceof ActivationPending && owner.established)) throw error
      if (this.#owners.get(id) === owner) await this.#retire(this.#owners, id)
      if (error instanceof Refusal) throw error
      throw new Refusal('Lux connection lost. Delivery is uncertain. Check state before retrying; the next call opens a fresh session. Re-subscribe and recover any lost form explicitly.')
    } finally {
      cancel.removeEventListener('abort', abandon)
      if (!cancel.aborted) owner.waiting--
    }
  }
}
