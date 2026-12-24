/** Adapt OpenCode permission prompts to cancellable Lux operations. */
import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import type { Plugin } from '@opencode/plugin'
import { Refusal } from './sessions.ts'

/** Background ping needs a permission rule before the next attempt can succeed. */
export class ReconnectDenied extends Refusal {}

/**
 * Ask the host to authorize one operation. A decline interrupts the requesting
 * agent turn but leaves an independent manager command's conversation running.
 * Cancellation targets only this prompt and can race approval, so callers
 * must check the signal again before dispatch.
 */
export async function authorize(
  ctx: Plugin.Context,
  sessionID: string,
  operation: string,
  signal: AbortSignal,
  manager: boolean,
  automatic = false,
): Promise<void> {
  signal.throwIfAborted()
  const token = randomUUID()
  let pending = true
  const cancel = async () => {
    // The host can still be evaluating the rules when cancellation arrives.
    // Wait for this exact prompt or the end of the assertion, whichever wins.
    for (let backoff = 20; pending; backoff = Math.min(1000, backoff * 2)) {
      const prompts = await ctx.permission.list({ sessionID })
      const prompt = prompts.find((p) => p.action === 'lux' && p.metadata?.token === token)
      if (!pending) {
        return
      }
      if (prompt) {
        await ctx.permission.reply({ sessionID, requestID: prompt.id, decision: 'reject' })
        return
      }
      await delay(backoff)
    }
  }
  const abort = () => {
    void cancel().catch(() => console.warn('Lux: permission cancellation failed.'))
  }
  signal.addEventListener('abort', abort, { once: true })
  try {
    await ctx.permission.assert({
      sessionID,
      action: 'lux',
      resources: [operation],
      metadata: { token, ...(automatic && { luxReconnect: true }) },
    })
  } catch (error) {
    if (automatic && !signal.aborted) {
      throw new ReconnectDenied('Allow Lux ping to reconnect.')
    }
    if (error instanceof Error && error.name === 'Tool.Error') {
      throw new Refusal(error.message)
    }
    if (error instanceof Error && error.name === 'Permission.DeclinedError') {
      // The stdio boundary cannot throw into OpenCode's tool runner.
      // End the requesting turn before returning a protocol error.
      if (!manager && !signal.aborted) {
        await ctx.session.interrupt({ sessionID, resume: false })
      }
      throw new Refusal('OpenCode declined this Lux request.')
    }
    throw new Refusal('Lux cannot verify OpenCode permissions. No operation was sent.')
  } finally {
    pending = false
    signal.removeEventListener('abort', abort)
  }
}
