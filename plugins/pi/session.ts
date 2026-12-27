import { randomBytes } from 'node:crypto'
import { homedir, hostname } from 'node:os'
import { join } from 'node:path'
import { active, checkout, monitor } from '../opencode/src/checkout.ts'
import { connect, endpoint, type Hub } from '../opencode/src/hub.ts'
import { CheckoutRefusal, Connection, type Lease } from './connection.ts'
import { Preference } from './preference.ts'

export interface Owner extends Lease {
  readonly hub: Hub
  authorize(): Promise<void>
}

/** A fresh listener key owns both the inbox and the MCP conversation. Never adopt an old key. */
type Dial = (url: URL, identity: Parameters<typeof connect>[1]) => Promise<Hub>

async function open(cwd: string, root: string, signal: AbortSignal, dial: Dial): Promise<Owner> {
  const revoked = new AbortController()
  const unwatch = monitor(root, (): void => revoked.abort())
  const cancel = AbortSignal.any([signal, revoked.signal])
  let hub: Hub | undefined
  try {
    if (!(await active(root))) throw Error('Lux is disabled')
    cancel.throwIfAborted()
    const identity = {
      kind: 'mcp-session',
      agent: 'pi',
      name: `Pi ${randomBytes(8).toString('hex')}`,
      host: hostname(),
      repo: root,
    } as const
    const url = endpoint(process.env.LUX_PI_URL ?? 'http://127.0.0.1:8430/mcp')
    const client = await dial(url, identity)
    hub = client
    if (!client.lost || !client.connectionID) throw Error('No Lux inbox')
    const result = await client.call('session_identify', identity, cancel)
    if (result.isError) throw Error('Lux refused session identity')
    return {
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
  } catch (error) {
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
): Connection<Owner> {
  const initial = checkout(cwd).catch((): undefined => undefined)
  const bound = async (check: boolean): Promise<string> => {
    const root = await initial
    if (!root) throw new CheckoutRefusal('Lux requires a Git checkout. Open one and reload Pi.')
    if (check && (await checkout(cwd)) !== root) {
      throw new CheckoutRefusal('Lux checkout changed. Reload Pi to use the new checkout.')
    }
    return root
  }
  return new Connection({
    async read(): Promise<boolean> {
      const root = await initial
      return root ? new Preference(directory, root, id).read() : false
    },
    async save(on: boolean): Promise<void> {
      await new Preference(directory, await bound(on), id).save(on)
    },
    async open(signal: AbortSignal): Promise<Owner> {
      return open(cwd, await bound(true), signal, dial)
    },
    report,
  })
}
