/** Coordinate Lux ownership, checkout activation and wake consent for OpenCode conversations. */
import { createHash, randomUUID } from 'node:crypto'
import { hostname } from 'node:os'
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args, Hub } from './hub.ts'
import type { Identity } from './listener.ts'
import type { Notices } from './notices.ts'
import { SceneIndex } from './scene-index.ts'
import type { Sidebar } from './rpc.ts'
import type { TerminalOrigin } from './origin.ts'
import type { DeliverySettings } from './delivery-settings.ts'

/** Host services needed to verify a conversation and act on its behalf. */
export interface Host {
  /** Resolve the live conversation's checkout or reject. Admin calls may inspect disabled checkouts. */
  verify(id: string, admin: boolean, title?: (title: string) => void): Promise<string>
  /** Require permission for one operation, distinguishing terminal requests from agent turns. */
  authorize(
    id: string,
    operation: string,
    signal: AbortSignal,
    manager: boolean,
    automatic?: boolean,
  ): Promise<void>
  /** Open a caller-owned session. Omit identity for a temporary administrative connection. */
  connect(identity?: Identity, origin?: TerminalOrigin): Promise<Hub>
  /** Recheck local activation without contacting the Hub. An unreadable policy may reject. */
  active?(root: string): Promise<boolean>
  /** Report policy changes that invalidate the owner and return a function to stop watching. */
  monitor?(root: string, revoke: () => void): () => void
}

/** A deliberate refusal whose message may be shown to the requester. */
export class Refusal extends Error {}
class ActivationPending extends Refusal {}

/** Resources for one generation of a conversation, retired together on loss of ownership. */
class Owner {
  friendly?: string
  renaming = Promise.resolve()
  readonly topics = new Set<string>()
  retry?: ReturnType<typeof setTimeout>
  recovering?: Promise<void>
  recoveryDelay = 500
  scenes = new SceneIndex()
  offline = false
  readonly stop = new AbortController()
  readonly generation = randomUUID()
  repo?: string
  approvals = 0
  waiting = 0
  established = false
  connectionID?: string
  notices?: Notices
  wake?: AbortController
  boundary = 0
  requesting?: AbortController
  lost?: AbortSignal
  notifying = false
  dirty = false
  unwatch?: () => void
  /** Keep checking activation during approval, connection use and pending wake consent. */
  get active() {
    return this.approvals > 0 || this.opening !== undefined || !!this.requesting
  }
  // A single in-flight handshake per owner; never serialize a publish behind recv.
  opening?: Promise<Hub>

  /** Abort outstanding work and release the Hub even if the handshake is still running. */
  async close(): Promise<void> {
    clearTimeout(this.retry)
    this.scenes.close()
    this.unwatch?.()
    this.stop.abort()
    let hub: Hub | undefined
    try {
      hub = await this.opening
    } catch {
      // The failed handshake already closed its transport and rejected the caller.
      return
    }
    await hub?.close()
  }
}

/** Keep conversation titles on one line. The Display escapes ImGui delimiters. */
export function menuTitle(title: string): string {
  const clean = title
    .toWellFormed()
    .replace(/[\p{Cc}\p{Zl}\p{Zp}\p{Bidi_Control}]/gu, ' ')
    .replace(/\s+/gu, ' ')
    .trim()
  if (!clean) {
    return 'OpenCode'
  }
  let short = ''
  let count = 0
  for (const { segment } of new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(
    clean,
  )) {
    if (++count > 48 || short.length + segment.length > 192) {
      return `OpenCode · ${short}…`
    }
    short += segment
  }
  return `OpenCode · ${clean}`
}

function identity(id: string, repo: string, owner: Owner): Identity {
  const label = createHash('sha256').update(id).update(owner.generation).digest('hex').slice(0, 16)
  return {
    kind: 'mcp-session',
    name: `OpenCode ${label}`,
    ...(owner.friendly && { friendly: owner.friendly }),
    host: hostname(),
    repo,
    agent: 'opencode',
  }
}

/**
 * Share one identified Hub session per conversation across agent and terminal
 * calls. Checkout administration uses separate connections so disabling Lux
 * can retire active owners without interrupting the administrative reply.
 */
export class Sessions {
  readonly #host: Host
  readonly #owners = new Map<string, Owner>()
  readonly #origins = new Map<string, TerminalOrigin>()

  /** A passive refresh can seed a missing origin but cannot displace an active terminal. */
  setOrigin(id: string, origin?: TerminalOrigin, passive = false) {
    if (origin && (!passive || !this.#origins.has(id))) {
      this.#origins.set(id, origin)
    }
  }
  readonly #admin = new Map<string, Owner>()
  readonly #changing = new Set<string>()
  #disconnected?: (id: string) => Promise<boolean>
  #delivery?: (id: string, root: string) => DeliverySettings
  #notify?: (id: string) => Promise<void>
  #deliver?: (id: string) => void
  #update?: (id: string) => Promise<void>
  #closed = false
  #watch?: ReturnType<typeof setTimeout>

  /** Start with no owners. Connections open on demand after host authorization. */
  constructor(host: Host) {
    this.#host = host
  }

  /** Use durable delivery settings when the host supplies persistent storage. */
  onPreferences(get: (id: string, root: string) => DeliverySettings) {
    this.#delivery = get
  }

  /** Resolve the saved choice for this verified owner, including during initial connection. */
  wakeSettings(id: string) {
    const owner = this.#owners.get(id)
    if (
      !owner?.repo ||
      owner.stop.signal.aborted ||
      owner.lost?.aborted ||
      this.#changing.has(owner.repo)
    ) {
      return
    }
    return this.#delivery?.(id, owner.repo)
  }

  /** Notify the sidebar even when a permission change happened in a background turn. */
  policyChanged(id: string, root: string) {
    if (this.#owners.get(id)?.repo === root) {
      this.#publish(id)
    }
  }

  /** Report a difference between the requested subscriptions and this live run. */
  restoring(id: string, topics: readonly string[]) {
    const owner = this.#owners.get(id)
    return (
      !!owner?.retry ||
      (owner?.topics.size ?? 0) !== topics.length ||
      topics.some((topic) => !owner?.topics.has(topic))
    )
  }

  /** Reconcile an active connection once a delayed preference save completes. */
  saved(id: string, root: string) {
    const owner = this.#owners.get(id)
    if (owner?.repo === root && owner.established) {
      void this.#restore(id, owner)
    }
    this.#publish(id)
  }

  #retryDelivery(id: string, owner: Owner) {
    if (owner.retry || owner.stop.signal.aborted || owner.lost?.aborted) {
      return
    }
    owner.retry = setTimeout(() => {
      owner.retry = undefined
      void this.#restore(id, owner)
    }, owner.recoveryDelay)
    owner.retry.unref()
    owner.recoveryDelay = Math.min(30000, owner.recoveryDelay * 2)
    this.#publish(id)
  }

  /** Retry only idempotent subscription changes and fresh checkpoint acquisition. */
  async #restore(id: string, owner: Owner) {
    if (!this.#delivery || !owner.repo || owner.stop.signal.aborted || owner.lost?.aborted) {
      return
    }
    if (owner.recovering) {
      await owner.recovering
      if (!owner.retry) {
        this.#retryDelivery(id, owner)
      }
      return
    }
    const settings = this.#delivery(id, owner.repo)
    clearTimeout(owner.retry)
    owner.retry = undefined
    const signal = AbortSignal.any([owner.stop.signal, AbortSignal.timeout(15000)])
    owner.recovering = (async () => {
      const desired = await settings.refresh()
      if (!desired.wake && this.grant(id)) {
        await this.wake(id, false, signal)
      }
      if (settings.pending) {
        return
      }
      for (const topic of new Set([...owner.topics, ...desired.topics])) {
        const subscribe = desired.topics.includes(topic)
        if (subscribe === owner.topics.has(topic)) {
          continue
        }
        if (desired !== (await settings.read())) {
          throw Error('Delivery choice changed')
        }
        const result = await this.call(
          id,
          subscribe ? 'topic_subscribe' : 'topic_unsubscribe',
          { topic },
          signal,
          true,
          true,
        )
        if (result.isError) {
          throw Error('Subscription unavailable')
        }
      }
      signal.throwIfAborted()
      if (
        settings.wakeConsent &&
        !owner.requesting &&
        !this.grant(id) &&
        desired === (await settings.read())
      ) {
        await this.wake(id, true, signal, true)
      }
      owner.recoveryDelay = 500
    })()
      .catch(() => this.#retryDelivery(id, owner))
      .finally(() => {
        owner.recovering = undefined
        this.#publish(id)
      })
    return owner.recovering
  }

  /** Check for an explicit disconnect before a tool can open a new session. */
  onDisconnected(check: (id: string) => Promise<boolean>) {
    this.#disconnected = check
  }

  /** Replace the inbox observer. Notifications can coalesce, so recheck `pending` on receipt. */
  onInbox(notify: (id: string) => Promise<void>) {
    this.#notify = notify
  }
  /** Install the wake handler. It must recheck the grant before starting a turn. */
  onDelivery(deliver: (id: string) => void) {
    this.#deliver = deliver
  }

  #monitor(id: string, owner: Owner, root: string) {
    owner.unwatch ??= this.#host.monitor?.(root, () => {
      if (this.#owners.get(id) === owner) {
        void this.#retire(this.#owners, id).catch(() =>
          console.warn('Lux: checkout cleanup failed.'),
        )
      }
    })
    this.#watchPolicy()
  }

  /** Install the sidebar refresh callback for connection and scene changes. */
  onUpdate(update: (id: string) => Promise<void>) {
    this.#update = update
  }
  #publish(id: string) {
    if (!this.#closed) {
      void this.#update?.(id).catch(() => console.warn('Lux sidebar update unavailable.'))
    }
  }

  /** Resolve the actual checkout, including a linked worktree sharing the project ID. */
  async root(id: string) {
    return this.#host.verify(id, true)
  }

  /** Verify the checkout and return cached state without opening a connection or requesting permissions. */
  async sidebar(id: string): Promise<Sidebar> {
    const root = await this.root(id)
    if (this.#host.active && !(await this.#host.active(root))) {
      return { status: 'disabled', wake: false, scenes: [] }
    }
    const owner = this.#owners.get(id)
    if (this.#closed || !owner?.established || owner.repo !== root || owner.lost?.aborted) {
      return { status: 'disconnected', wake: false, scenes: [] }
    }
    return {
      status: owner.offline ? 'offline' : 'connected',
      wake: !!this.grant(id),
      scenes: owner.scenes.titles,
    }
  }

  /** Replace a lost connection, ping the Display and reload owned scenes if the Display responds. */
  async connect(id: string, signal: AbortSignal, automatic = false) {
    if (this.#owners.get(id)?.lost?.aborted) {
      await this.#retire(this.#owners, id)
    }
    signal.throwIfAborted()
    await this.call(id, 'ping', {}, signal, true, automatic)
    const owner = this.#owners.get(id)
    if (!automatic && owner && !owner.offline) {
      await this.call(id, 'scene_ls', {}, signal, true)
    }
    return this.sidebar(id)
  }

  /** Recheck activation and require both wake and receive permissions before automatic delivery. */
  async authorizeWake(id: string, signal: AbortSignal) {
    const root = await this.#host.verify(id, false)
    if (this.#delivery && !(await this.#delivery(id, root).refresh()).wake) {
      await this.wake(id, false, signal)
      throw new Refusal('Lux wake is off.')
    }
    signal.throwIfAborted()
    await this.#host.authorize(id, 'wake', signal, true, true)
    await this.#host.authorize(id, 'topic_recv', signal, true, true)
  }

  /**
   * Return the current consent signal, or undefined when wake is off or lost.
   * Revision zero means no pending hint newer than the consent checkpoint.
   */
  grant(id: string) {
    const owner = this.#owners.get(id)
    if (!owner?.wake || owner.wake.signal.aborted || owner.lost?.aborted || !owner.established) {
      return
    }
    const revision = owner.notices?.pending ? owner.notices.revision : 0
    return { signal: owner.wake.signal, revision: revision > owner.boundary ? revision : 0 }
  }

  /**
   * Read consent when `enabled` is omitted. Turning wake off also cancels a
   * pending request. Enabling requires permission and a Hub checkpoint so
   * earlier hints cannot start a turn. Unsupported or changed sessions reject.
   */
  async wake(
    id: string,
    enabled: boolean | 'toggle' | undefined,
    signal: AbortSignal,
    automatic = false,
  ) {
    if (enabled === undefined) {
      return !!this.grant(id)
    }
    if (enabled === 'toggle') {
      enabled = !this.grant(id) && !this.#owners.get(id)?.requesting
    }
    if (!enabled) {
      this.#owners.get(id)?.requesting?.abort()
      this.#owners.get(id)?.wake?.abort()
      return false
    }
    const owner = this.#owners.get(id) ?? new Owner()
    this.#owners.set(id, owner)
    owner.wake?.abort()
    owner.requesting?.abort()
    const consent = (owner.requesting = new AbortController())
    const cancel = AbortSignal.any([owner.stop.signal, consent.signal, signal])
    try {
      const root = await this.#host.verify(id, false)
      cancel.throwIfAborted()
      if (this.#closed || this.#changing.has(root) || (owner.repo && owner.repo !== root)) {
        throw new Refusal('Lux checkout changed. Check /lux/status.')
      }
      owner.repo = root
      this.#monitor(id, owner, root)
      if (owner.established) {
        const hub = await owner.opening
        if (owner.repo !== root || !hub || hub.lost?.aborted) {
          throw new Refusal('Lux disconnected. Use /lux/connect.')
        }
        if (!hub.notices) {
          throw new Refusal('The running Lux Hub does not support wake. Use /lux/topic-recv.')
        }
      }
      cancel.throwIfAborted()
      await this.#host.authorize(id, 'wake', cancel, true, automatic)
      await this.#host.authorize(id, 'topic_recv', cancel, true, true)
      await this.#host.authorize(id, 'session_ls', cancel, true, true)
      cancel.throwIfAborted()
      if (!owner.established) {
        await this.call(id, 'ping', {}, cancel, true)
      }
      const hub = await owner.opening
      const verified = await this.#host.verify(id, false)
      cancel.throwIfAborted()
      if (
        verified !== root ||
        owner.repo !== root ||
        !hub ||
        hub.lost?.aborted ||
        this.#owners.get(id) !== owner
      ) {
        throw new Refusal('Lux disconnected. Use /lux/connect.')
      }
      if (!hub.notices) {
        throw new Refusal('The running Lux Hub does not support wake. Use /lux/topic-recv.')
      }
      if (!hub.checkpoint) {
        throw new Refusal('The Hub cannot confirm new input. Use /lux/topic-recv.')
      }
      const boundary = await hub.checkpoint(cancel)
      cancel.throwIfAborted()
      if (hub.lost?.aborted || this.#changing.has(root)) {
        throw new Refusal('Lux session changed.')
      }
      owner.boundary = boundary
      owner.wake = consent
      owner.lost = hub.lost
      const revoke = () => {
        consent.abort()
        void this.#changed(id, owner)
      }
      hub.lost?.addEventListener('abort', revoke, { once: true, signal: consent.signal })
      owner.stop.signal.addEventListener('abort', () => consent.abort(), {
        once: true,
        signal: consent.signal,
      })
      if (this.grant(id)?.revision) {
        this.#deliver?.(id)
      }
      return true
    } catch (error) {
      consent.abort()
      throw error
    } finally {
      if (owner.requesting === consent) {
        owner.requesting = undefined
      }
      if (!owner.active) {
        owner.unwatch?.()
        owner.unwatch = undefined
      }
    }
  }

  /** Read the latest inbox hint without consuming input. Return false if ownership cannot be verified. */
  async pending(id: string): Promise<boolean> {
    const owner = this.#owners.get(id)
    if (!owner?.notices || this.#closed) {
      return false
    }
    try {
      return (
        (await this.#host.verify(id, false)) === owner.repo &&
        this.#owners.get(id) === owner &&
        owner.notices.pending
      )
    } catch {
      return false
    }
  }

  async #changed(id: string, owner: Owner) {
    owner.dirty = true
    if (owner.notifying) {
      return
    }
    owner.notifying = true
    try {
      while (owner.dirty && !owner.stop.signal.aborted && this.#owners.get(id) === owner) {
        owner.dirty = false
        // The event only invalidates cached state. The recipient rechecks
        // this exact session via pending, even if the notice was delayed.
        try {
          await this.#notify?.(id)
        } catch {
          console.warn('Lux inbox notification unavailable. Use /lux/refresh.')
        }
      }
    } finally {
      owner.notifying = false
    }
  }

  /** Return the cached Hub key for matching roster entries, if assigned. This does not check liveness. */
  connection(id: string): string | undefined {
    return this.#owners.get(id)?.connectionID
  }

  /** Return the established owner's pseudonym. A replacement owner receives a different label. */
  label(id: string): string | undefined {
    const owner = this.#owners.get(id)
    return owner?.established && owner.repo ? identity(id, owner.repo, owner).name : undefined
  }

  /** Retire both regular and administrative work when a conversation moves, archives or ends. */
  async remove(id: string): Promise<void> {
    this.#origins.delete(id)
    await Promise.all([this.#retire(this.#owners, id), this.#retire(this.#admin, id)])
  }

  async #retire(map: Map<string, Owner>, id: string): Promise<void> {
    const owner = map.get(id)
    map.delete(id)
    if (owner && map === this.#owners) {
      this.#publish(id)
    }
    if (owner?.notices?.pending && !this.#closed) {
      void this.#notify?.(id).catch(() =>
        console.warn('Lux: failed to clear the retired inbox indicator.'),
      )
    }
    await owner?.close()
  }

  // The CLI or another location can withdraw a checkout while an agent is
  // idle or parked in recv. Check only local markers, never consume an event.
  #watchPolicy(): void {
    if (this.#watch || this.#closed || !this.#host.active) {
      return
    }
    const active = this.#host.active
    const check = async () => {
      try {
        const snapshot = [...this.#owners].filter(([, owner]) => owner.active)
        for (const root of new Set(snapshot.map(([, owner]) => owner.repo))) {
          if (!root || (await active(root).catch(() => false))) {
            continue
          }
          await this.#revoke(root, snapshot)
        }
      } finally {
        this.#watch = undefined
        if ([...this.#owners.values()].some((owner) => owner.active)) {
          this.#watchPolicy()
        }
      }
    }
    this.#watch = setTimeout(() => {
      void check().catch(() => console.warn('Lux: checkout revocation cleanup failed.'))
    }, 1000)
    this.#watch.unref()
  }

  async #revoke(repo: string, snapshot: [string, Owner][]): Promise<void> {
    await Promise.all(
      snapshot.map(async ([id, owner]) => {
        if (owner.repo === repo && this.#owners.get(id) === owner) {
          await this.#retire(this.#owners, id)
        }
      }),
    )
  }

  /** Stop policy polling, refuse future tool calls and retire every conversation. */
  async close(): Promise<void> {
    this.#closed = true
    this.#origins.clear()
    clearTimeout(this.#watch)
    await Promise.all(
      [...new Set([...this.#owners.keys(), ...this.#admin.keys()])].map((id) => this.remove(id)),
    )
  }

  /** Serialize title changes without delaying revocation or creating an owner. */
  async renamed(id: string, title: string) {
    const owner = this.#owners.get(id)
    if (!owner) {
      return
    }
    if (!owner.opening) {
      owner.friendly = menuTitle(title)
      return
    }
    if (!owner.repo || !owner.friendly) {
      return
    }
    const { opening, repo } = owner
    let stage = 'connection'
    owner.renaming = owner.renaming
      .then(async () => {
        const hub = await opening
        stage = 'checkout verification'
        if (
          owner.stop.signal.aborted ||
          !owner.friendly ||
          this.#owners.get(id) !== owner ||
          (await this.#host.verify(id, false)) !== repo
        ) {
          return
        }
        owner.stop.signal.throwIfAborted()
        const friendly = menuTitle(title)
        stage = 'session_identify'
        const reply = await hub.call(
          'session_identify',
          { ...identity(id, repo, owner), friendly },
          owner.stop.signal,
        )
        if (reply.isError) {
          throw new Refusal('Lux could not refresh the menu title.')
        }
        owner.friendly = friendly
      })
      .catch(() => {
        if (!owner.stop.signal.aborted) {
          // Forwarding a raw validation error could expose the title or path.
          console.warn(`Lux could not refresh the menu title during ${stage}.`)
        }
      })
    await owner.renaming
  }

  async #open(id: string, repo: string, owner: Owner, origin: TerminalOrigin): Promise<Hub> {
    owner.friendly ??= 'OpenCode'
    const declaration = identity(id, repo, owner)
    const hub = await this.#host.connect(declaration, origin)
    try {
      owner.stop.signal.throwIfAborted()
      let result = await hub.call('session_identify', declaration, owner.stop.signal)
      // Only repeat identification after explicit rejection of the optional field.
      if (
        result.isError &&
        result.content.some(
          (block) =>
            block.type === 'text' &&
            block.text.includes('\nfriendly\n  Unexpected keyword argument'),
        )
      ) {
        owner.stop.signal.throwIfAborted()
        owner.friendly = undefined
        result = await hub.call('session_identify', identity(id, repo, owner), owner.stop.signal)
      }
      if (result.isError) {
        throw new Refusal('Lux could not identify this OpenCode conversation.')
      }
      return hub
    } catch (error) {
      await hub.close()
      throw error
    }
  }

  /**
   * Authorize each call and recheck the checkout before dispatch. Concurrent
   * calls share a handshake so a blocked receive cannot hold up a publish.
   * Tool errors return as results. Policy refusals, cancellation and connection
   * loss reject; check Hub state before retrying an uncertain delivery.
   */
  async call(
    id: string,
    name: string,
    args: Args,
    cancel: AbortSignal,
    manager = false,
    automatic = false,
  ): Promise<CallToolResult> {
    if (this.#closed || !/^ses_[\w-]{1,124}$/.test(id)) {
      throw new Refusal('Inactive OpenCode conversation.')
    }
    cancel.throwIfAborted()
    const admin = name === 'status' || name === 'enablement'
    // Capture the sender before verification or an interactive permission wait.
    const origin = this.#origins.get(id) ?? { terminal: '', pane: '' }
    const map = admin ? this.#admin : this.#owners
    const owner = map.get(id) ?? new Owner()
    map.set(id, owner)
    const signal = AbortSignal.any([cancel, owner.stop.signal])
    const verify = async () => {
      const repo = await this.#host.verify(id, admin, (title) => {
        if (!owner.opening) {
          owner.friendly ??= menuTitle(title)
        }
      })
      signal.throwIfAborted()
      if (!admin && this.#changing.has(repo)) {
        throw new ActivationPending('Lux activation is changing. Check /lux/status.')
      }
      return repo
    }
    const repo = await verify()
    if (!admin && !owner.established && this.#disconnected && (await this.#disconnected(id))) {
      throw new Refusal('Lux disconnected. Use /lux/connect.')
    }
    signal.throwIfAborted()
    if (owner.repo && owner.repo !== repo) {
      if (map.get(id) === owner) {
        await this.#retire(map, id)
      }
      throw new Refusal('Checkout changed. Start a fresh Lux session.')
    }
    owner.repo = repo
    if (args.repo != null && args.repo !== repo) {
      throw new Refusal('Lux requires the active checkout.')
    }
    if (name === 'enablement') {
      if (args.clear_opt_out || args.opt_out) {
        throw new Refusal('Change project opt-out policy explicitly with the Lux CLI.')
      }
      if (
        (args.action !== 'enable' && args.action !== 'disable') ||
        (args.scope != null && args.scope !== 'project' && args.scope !== 'local')
      ) {
        throw new Refusal('Expected enable or disable with local or project scope.')
      }
      args = { ...args, scope: args.scope ?? 'local', integration: 'opencode' }
    }
    // frame_end also accepts a global ID from frame_ls. Agents may only
    // close their own local names, even when they can see the shared roster.
    if (
      name === 'frame_end' &&
      (typeof args.frame_id !== 'string' || args.frame_id.includes('\x1f'))
    ) {
      throw new Refusal('Use a local frame ID belonging to this conversation.')
    }
    if (
      name === 'callback_register' ||
      name === 'service_register' ||
      args.frame_end_action === 'owner'
    ) {
      throw new Refusal(
        'This operation needs an applet with a service listener. For agent menus use menu_set and topic_recv.',
      )
    }
    if (name === 'session_identify') {
      const declaration = identity(id, repo, owner)
      if (
        Object.entries(args).some(
          ([key, value]) => value != null && value !== Reflect.get(declaration, key),
        )
      ) {
        throw new Refusal('OpenCode manages the Lux identity for this conversation.')
      }
    }
    const operation =
      name === 'enablement' ? `enablement ${args.action} ${args.scope ?? 'local'}` : name
    if (!admin) {
      this.#monitor(id, owner, repo)
      owner.approvals++
    }
    try {
      await this.#host.authorize(id, operation, signal, manager, automatic)
      if (!admin && (await verify()) !== repo) {
        throw new Refusal('Checkout changed during authorization.')
      }
    } catch (error) {
      if (!owner.opening && !owner.requesting && owner.approvals === 1) {
        owner.unwatch?.()
        owner.unwatch = undefined
      }
      throw error
    } finally {
      if (!admin) {
        owner.approvals--
      }
    }
    if (admin) {
      const changing = name === 'enablement'
      if (changing) {
        if (this.#changing.has(repo)) {
          throw new Refusal('Lux activation is already changing.')
        }
        this.#changing.add(repo)
      }
      let hub: Hub | undefined
      try {
        if ((await verify()) !== repo) {
          throw new Refusal('Checkout changed during authorization.')
        }
        hub = await this.#host.connect()
        if ((await verify()) !== repo) {
          throw new Refusal('Checkout changed during connection.')
        }
        const before = [...this.#owners]
        const result = await hub.call(name, { ...args, repo }, signal)
        if (
          name === 'enablement' &&
          args.action === 'disable' &&
          !result.isError &&
          result.content.some(
            (block) => block.type === 'text' && block.text.startsWith('Lux repo integration: off'),
          ) &&
          !(await this.#host.active?.(repo))
        ) {
          await this.#revoke(repo, before)
        }
        return result
      } finally {
        if (changing) {
          this.#changing.delete(repo)
        }
        await hub?.close()
      }
    }
    owner.waiting++
    const abandon = () => {
      owner.waiting--
      if (!owner.established && !owner.waiting && map.get(id) === owner) {
        void this.#retire(map, id).catch(() =>
          console.warn('Lux: abandoned handshake cleanup failed.'),
        )
      }
    }
    cancel.addEventListener('abort', abandon, { once: true })
    let topicEdited = false
    try {
      const topic = typeof args.topic === 'string' ? args.topic : undefined
      const changingTopic =
        topic !== undefined && (name === 'topic_subscribe' || name === 'topic_unsubscribe')
      if (!automatic && changingTopic && this.#delivery && !topic.startsWith('lux.')) {
        await this.#delivery(id, repo).edit((current) => {
          const topics = new Set(current.topics)
          if (name === 'topic_subscribe') {
            topics.add(topic)
          } else {
            topics.delete(topic)
          }
          return { ...current, topics: [...topics] }
        })
        topicEdited = true
        signal.throwIfAborted()
      }
      owner.opening ??= this.#open(id, repo, owner, origin).catch((error) => {
        // An aborted waiter may already have gone away. Never cache a failed
        // handshake, even if all callers were cancelled while it was opening.
        if (this.#owners.get(id) === owner) {
          this.#owners.delete(id)
        }
        owner.unwatch?.()
        owner.stop.abort()
        throw error
      })
      this.#watchPolicy()
      const hub = await owner.opening
      if ((await verify()) !== repo) {
        throw new Refusal('Checkout changed during connection.')
      }
      signal.throwIfAborted()
      const fresh = !owner.established
      if (fresh) {
        if (hub.scenes) {
          owner.scenes = hub.scenes
          owner.scenes.onChange(() => this.#publish(id), owner.stop.signal)
        }
        owner.lost = hub.lost
        hub.lost?.addEventListener('abort', () => this.#publish(id), {
          once: true,
          signal: owner.stop.signal,
        })
      }
      owner.established = true
      owner.connectionID = hub.connectionID
      if (fresh && !changingTopic) {
        await this.#restore(id, owner)
        signal.throwIfAborted()
      }
      // The Hub can commit registration even if its reply is cancelled.
      // Arm after authorization and before sending either request.
      if (!owner.notices && hub.notices && (name === 'topic_subscribe' || name === 'menu_set')) {
        owner.notices = hub.notices
        owner.notices.arm(() => {
          // Capture consent on arrival. A delayed UI update must never start a turn.
          if (this.#owners.get(id) !== owner || owner.stop.signal.aborted) {
            return
          }
          if (this.grant(id)) {
            this.#deliver?.(id)
          }
          void this.#changed(id, owner)
        })
      }
      const before = owner.scenes.version
      let result: CallToolResult
      if (name === 'session_identify') {
        const request = owner.renaming.then(async () => {
          signal.throwIfAborted()
          if ((await verify()) !== repo) {
            throw new Refusal('Checkout changed during identification.')
          }
          return hub.call(name, identity(id, repo, owner), signal)
        })
        // The caller receives the error. Keep later title changes runnable.
        owner.renaming = request.then(
          () => undefined,
          () => undefined,
        )
        result = await request
      } else {
        result = await hub.call(name, args, signal, origin)
      }
      signal.throwIfAborted()
      if (changingTopic && !result.isError) {
        topicEdited = false
        if (name === 'topic_subscribe') {
          owner.topics.add(topic)
        } else {
          owner.topics.delete(topic)
        }
        if (fresh) {
          await this.#restore(id, owner)
        } else if (this.#delivery) {
          const desired = await this.#delivery(id, repo).read()
          if (desired.topics.includes(topic) !== owner.topics.has(topic)) {
            this.#retryDelivery(id, owner)
          }
        }
      }
      if (name === 'ping') {
        owner.offline =
          !!result.isError ||
          !result.content.some((c) => c.type === 'text' && c.text.startsWith('pong'))
      }
      const updated =
        (!hub.scenes || name === 'scene_ls') &&
        owner.connectionID &&
        owner.scenes.apply(name, args, result, owner.connectionID, before, () => this.#publish(id))
      if (fresh || updated || name === 'ping') {
        this.#publish(id)
      }
      return result
    } catch (error) {
      // A policy edit in flight pauses dispatch. Only actual revocation
      // should tear down an established owner and its form subscriptions.
      if (signal.aborted || (error instanceof ActivationPending && owner.established)) {
        throw error
      }
      if (this.#owners.get(id) === owner) {
        await this.#retire(this.#owners, id)
      }
      if (error instanceof Refusal) {
        throw error
      }
      throw new Refusal(
        'Lux connection lost. Delivery is uncertain. Check state before retrying; the next call opens a fresh session. Verify any interrupted form.',
      )
    } finally {
      if (topicEdited && owner.established) {
        this.#retryDelivery(id, owner)
      }
      cancel.removeEventListener('abort', abandon)
      if (!cancel.aborted) {
        owner.waiting--
      }
    }
  }
}
