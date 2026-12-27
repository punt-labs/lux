/** Adapt OpenCode permission prompts to cancellable Lux operations. */
import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import type { Plugin } from '@opencode/plugin'
import { Refusal } from './sessions.ts'
import type { DeliverySettings } from './delivery-settings.ts'
import type { PermissionEvaluation } from '@opencode/plugin/promise/permission'

const deliveryOperations = new Set(['ping', 'wake', 'topic_recv', 'topic_subscribe', 'session_ls'])

/** Bind consent to one pending assertion. Never accept an operation list or a caller-supplied flag. */
export class WakePermissions {
  readonly #requests = new Map<
    string,
    {
      sessionID: string
      operation: string
      signal: AbortSignal
      settings: DeliverySettings
      consent: symbol
      used: boolean
    }
  >()

  /** Refresh saved consent before submitting a permission request to OpenCode. */
  async begin(
    token: string,
    sessionID: string,
    operation: string,
    signal: AbortSignal,
    settings: DeliverySettings | undefined,
  ) {
    if (!settings || !deliveryOperations.has(operation)) {
      return
    }
    await settings.refresh()
    signal.throwIfAborted()
    const consent = settings.wakeConsent
    if (consent) {
      this.#requests.set(token, { sessionID, operation, signal, settings, consent, used: false })
    }
  }

  /** Match the actual permission evaluation from this plugin and conversation. */
  evaluate(event: PermissionEvaluation) {
    const token = event.metadata?.token
    if (event.action !== 'lux' || typeof token !== 'string' || event.resources.length !== 1) {
      return
    }
    const request = this.#requests.get(token)
    if (
      !request ||
      request.sessionID !== event.sessionID ||
      request.operation !== event.resources[0] ||
      request.signal.aborted ||
      request.settings.wakeConsent !== request.consent
    ) {
      return
    }
    if (event.effect === 'ask') {
      request.used = true
      event.effect = 'allow'
    }
  }

  /** Explicit denies can bypass the hook. Record the host's final decision. */
  result(token: string, denied: boolean) {
    const request = this.#requests.get(token)
    if (!request || request.signal.aborted) {
      return
    }
    const { settings, operation } = request
    if (request.used && settings.wakeConsent !== request.consent) {
      throw new Refusal('Lux wake consent changed.')
    }
    if (settings.wakeConsent === request.consent) {
      settings.decision(operation, denied)
    }
  }

  /** Never reuse a request token across assertions. */
  end(token: string) {
    this.#requests.delete(token)
  }
}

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
  wake?: { permissions: WakePermissions; settings: DeliverySettings | undefined },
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
    await wake?.permissions.begin(token, sessionID, operation, signal, wake.settings)
    signal.throwIfAborted()
    await ctx.permission.assert({
      sessionID,
      action: 'lux',
      resources: [operation],
      metadata: { token, ...(automatic && { luxReconnect: true }) },
    })
    wake?.permissions.result(token, false)
  } catch (error) {
    if (error instanceof Refusal) {
      throw error
    }
    if (error instanceof Error && error.name === 'Tool.Error') {
      wake?.permissions.result(token, true)
    }
    if (automatic && !signal.aborted) {
      throw new ReconnectDenied(`Allow Lux ${operation} to reconnect.`)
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
    wake?.permissions.end(token)
    pending = false
    signal.removeEventListener('abort', abort)
  }
}
