import { randomBytes } from 'node:crypto'
import { homedir, hostname } from 'node:os'
import { join } from 'node:path'
import { active, checkout, monitor } from '../opencode/src/checkout.ts'
import { connect, endpoint, type Hub } from '../opencode/src/hub.ts'
import { menuTitle } from '../opencode/src/sessions.ts'
import { CheckoutRefusal, Connection, type Lease } from './connection.ts'
import { Preference, PrivateFile } from './preference.ts'
import { Topics } from './topics.ts'
import { Wake, type WakeHost } from './wake.ts'

export interface Owner extends Lease {
  readonly hub: Hub
  readonly topics: Pick<Topics, 'change' | 'mayReceive'>
  authorize(): Promise<void>
}

/** A fresh listener key owns both the inbox and the MCP conversation. Never adopt an old key. */
type Dial = (url: URL, identity: Parameters<typeof connect>[1]) => Promise<Hub>

async function requireActivation(root: string): Promise<void> {
  if (!(await active(root).catch((): boolean => false))) {
    throw new CheckoutRefusal(
      'Lux is disabled or activation is unreadable. Check /lux status before /lux connect.',
    )
  }
}

async function open(
  cwd: string,
  root: string,
  signal: AbortSignal,
  dial: Dial,
  topics: Topics,
  title: () => string,
): Promise<Owner & { refreshTitle(): Promise<void> }> {
  const revoked = new AbortController()
  const unwatch = monitor(root, (): void => revoked.abort())
  const cancel = AbortSignal.any([signal, revoked.signal])
  let hub: Hub | undefined
  try {
    await requireActivation(root)
    cancel.throwIfAborted()
    const identity = {
      kind: 'mcp-session',
      agent: 'pi',
      name: `Pi ${randomBytes(8).toString('hex')}`,
      friendly: title(),
      host: hostname(),
      repo: root,
    } as const
    const url = endpoint(process.env.LUX_PI_URL ?? 'http://127.0.0.1:8430/mcp')
    const client = await dial(url, identity)
    hub = client
    if (!client.lost || !client.connectionID) throw Error('No Lux inbox')
    const result = await client.call('session_identify', identity, cancel)
    if (result.isError) throw Error('Lux refused session identity')
    let shown = identity.friendly
    const owner: Owner & { refreshTitle(): Promise<void> } = {
      async refreshTitle(): Promise<void> {
        const friendly = title()
        if (shown === friendly) return
        await this.authorize()
        this.lost.throwIfAborted()
        const updated = await client.call('session_identify', { ...identity, friendly }, this.lost)
        if (updated.isError) throw Error('Lux refused the menu title.')
        shown = friendly
      },
      topics,
      hub: client,
      lost: AbortSignal.any([client.lost, cancel]),
      async authorize(): Promise<void> {
        if ((await checkout(cwd)) !== root || !(await active(root))) {
          revoked.abort()
          throw Error('Lux checkout changed or disabled.')
        }
      },
      close(): Promise<void> {
        unwatch()
        return client.close()
      },
    }
    await topics.restore(owner)
    return owner
  } catch (error) {
    revoked.abort()
    unwatch()
    await hub?.close()
    throw error
  }
}

/** Keep preferences outside untrusted worktrees. Opening a checkout alone never grants access. */
export function session(
  cwd: string,
  id: string,
  report: (message: string) => void,
  dial: Dial = connect,
  directory: string = join(homedir(), '.punt-labs', 'lux', 'pi'),
  delivery?: Pick<WakeHost, 'idle' | 'send'>,
  name: () => string | undefined = (): undefined => undefined,
): Connection<Owner> & { wake?: Wake; refreshTitle(): Promise<void> } {
  const title = (): string => menuTitle(name() ?? '', 'Pi')
  let activeOwner: Awaited<ReturnType<typeof open>> | undefined
  let changes = Promise.resolve()
  function refreshTitle(): Promise<void> {
    const owner = activeOwner
    if (!owner || owner.lost.aborted) return Promise.resolve()
    changes = changes
      .then((): Promise<void> => owner.refreshTitle())
      .catch((): void => {
        if (!owner.lost.aborted) report('Lux could not update the Projects menu title.')
      })
    return changes
  }
  const initial = checkout(cwd).catch((): undefined => undefined)
  const bound = async (check: boolean): Promise<string> => {
    const root = await initial
    if (!root) throw new CheckoutRefusal('Lux requires a Git checkout. Open one and reload Pi.')
    if (check && (await checkout(cwd)) !== root) {
      throw new CheckoutRefusal('Lux checkout changed. Reload Pi to use the new checkout.')
    }
    return root
  }
  const wake =
    delivery &&
    new Wake({
      ...delivery,
      report,
      read: async (): Promise<boolean> => new Preference(directory, await bound(true), id, 'wake').read(),
      save: async (on: boolean): Promise<void> =>
        new Preference(directory, await bound(on), id, 'wake').save(on),
    })
  let topics: Topics | undefined
  const connection = new Connection({
    async stop(): Promise<void> {
      await Promise.all([topics?.stop(), wake?.stop()])
    },
    async read(): Promise<boolean> {
      const root = await initial
      if (!root) return false
      const enabled = await new Preference(directory, root, id).read()
      if (!enabled) await wake?.restorePaused()
      return enabled
    },
    async save(on: boolean): Promise<void> {
      const root = await bound(on)
      if (on) await requireActivation(root)
      await new Preference(directory, root, id).save(on)
    },
    async open(signal: AbortSignal): Promise<Owner> {
      const root = await bound(true)
      topics ??= new Topics(new PrivateFile(directory, root, id, 'topics'), report)
      const owner = await open(cwd, root, signal, dial, topics, title)
      if (!owner.lost.aborted) {
        activeOwner = owner
        await refreshTitle()
        await wake?.attach(owner)
      }
      return owner
    },
    report,
  })
  return Object.assign(connection, { wake, refreshTitle })
}
