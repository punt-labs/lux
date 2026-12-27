import type { ExtensionAPI, ExtensionCommandContext } from '@earendil-works/pi-coding-agent'

type Context = Pick<ExtensionCommandContext, 'cwd'> & {
  ui: Pick<ExtensionCommandContext['ui'], 'notify'>
}

type Host = Pick<ExtensionAPI, 'exec'> & {
  registerCommand(
    name: string,
    command: { description: string; handler(input: string, ctx: Context): Promise<void> },
  ): void
}

/** Only return successful output. A stopped Display is a useful warning, not a successful probe. */
async function probe(pi: Host, ctx: Context, command: 'status' | 'ping'): Promise<string | undefined> {
  let result: Awaited<ReturnType<Host['exec']>>
  try {
    result = await pi.exec('lux', [command], { cwd: ctx.cwd, timeout: 15000, maxBuffer: 8192 })
  } catch {
    ctx.ui.notify('Cannot start lux. Check that the Lux CLI is installed and on PATH.', 'error')
    return
  }
  const text = result.stdout.trim()
  if (!result.killed && !result.truncated && text) {
    if (result.code === 0) return text
    // Lux exits 1 for a stopped Display as well as for command failures.
    if (
      command === 'status' &&
      result.code === 1 &&
      /^Lux repo integration: .+\r?\nDisplay not running at .+$/.test(text)
    ) {
      ctx.ui.notify(text, 'warning')
      return
    }
  }
  const advice = command === 'ping' ? 'Check the Hub and Display' : 'Check PATH'
  ctx.ui.notify(`Lux ${command} unavailable. ${advice} and run lux ${command} in this checkout.`, 'error')
}

/** Register explicit diagnostics. Loading the extension never starts Lux. */
export default function lux(pi: Host): void {
  pi.registerCommand('lux', {
    description: 'Check Lux activation and Display status or ping the Display without a model turn',
    async handler(input: string, ctx: Context): Promise<void> {
      const command = input.trim() || 'status'
      if (command !== 'status' && command !== 'ping') {
        ctx.ui.notify('Usage: /lux status | ping', 'warning')
        return
      }
      const status = await probe(pi, ctx, 'status')
      if (!status) return
      if (command === 'status') {
        ctx.ui.notify(status, 'info')
        return
      }
      if (!/^Lux repo integration: enabled(?: — |\r?\n)/.test(status)) {
        ctx.ui.notify('Lux is not enabled in this checkout. Check /lux status.', 'warning')
        return
      }
      const reply = await probe(pi, ctx, 'ping')
      if (reply) ctx.ui.notify(reply, 'info')
    },
  })
}

lux satisfies (pi: ExtensionAPI) => void
