import { createHash } from 'node:crypto'
import { hostname } from 'node:os'
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args, Hub } from './hub.ts'

export interface Host {
  verify(id: string, admin: boolean): Promise<string>
  authorize(id: string, operation: string, signal: AbortSignal): Promise<void>
  connect(): Promise<Hub>
}

export class Refusal extends Error {}

class Owner {
  readonly stop = new AbortController()
  // A single in-flight handshake per owner; never serialize a publish behind recv.
  opening?: Promise<Hub>

  async close(): Promise<void> {
    this.stop.abort()
    const hub = await this.opening?.catch(() => undefined)
    await hub?.close()
  }
}

function identity(id: string, repo: string) {
  const label = createHash('sha256').update(id).digest('hex').slice(0, 10)
  return { kind: 'mcp-session', name: `OpenCode ${label}`, host: hostname(), repo, agent: 'opencode' }
}

export class Sessions {
  readonly #host: Host
  readonly #owners = new Map<string, Owner>()
  #closed = false

  constructor(host: Host) { this.#host = host }

  async remove(id: string): Promise<void> {
    const owner = this.#owners.get(id)
    this.#owners.delete(id)
    await owner?.close()
  }

  async reset(): Promise<void> {
    await Promise.all([...this.#owners.keys()].map(id => this.remove(id)))
  }

  async close(): Promise<void> {
    this.#closed = true
    await this.reset()
  }

  async #open(id: string, repo: string, owner: Owner): Promise<Hub> {
    const hub = await this.#host.connect()
    try {
      owner.stop.signal.throwIfAborted()
      const result = await hub.call('session_identify', identity(id, repo), owner.stop.signal)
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
    if (args.repo != null && args.repo !== repo) throw new Refusal('Lux requires the active checkout.')
    if (name === 'enablement') {
      if (!['enable', 'disable'].includes(String(args.action)) ||
          !['local', 'project'].includes(String(args.scope ?? 'local'))) {
        throw new Refusal('Expected enable or disable with local or project scope.')
      }
      args = { ...args, scope: args.scope ?? 'local', integration: 'opencode' }
    }
    // frame_end also accepts a global ID from frame_ls. Agents may only
    // close their own local names, even when they can see the shared roster.
    if (name === 'frame_end' && (typeof args.frame_id !== 'string' || args.frame_id.includes('\x1f'))) {
      throw new Refusal('Use a local frame ID belonging to this conversation.')
    }
    if (name === 'session_identify') {
      const declaration = identity(id, repo)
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
        if (name === 'enablement' && args.action === 'disable' && !result.isError) await this.reset()
        return result
      } finally { await hub.close() }
    }
    try {
      const hub = await (owner.opening ??= this.#open(id, repo, owner))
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
