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

/** Register an explicit, read-only checkout check. Loading the extension never starts Lux. */
export default function lux(pi: Host): void {
  pi.registerCommand('lux', {
    description: 'Check Lux checkout activation and Display status without starting a model turn',
    async handler(input: string, ctx: Context): Promise<void> {
      const command = input.trim()
      if (command && command !== 'status') {
        ctx.ui.notify('Usage: /lux status', 'warning')
        return
      }
      let result: Awaited<ReturnType<Host['exec']>>
      try {
        result = await pi.exec('lux', ['status'], { cwd: ctx.cwd, timeout: 10000, maxBuffer: 8192 })
      } catch {
        ctx.ui.notify('Cannot start lux. Check that the Lux CLI is installed and on PATH.', 'error')
        return
      }
      const status = result.stdout.trim()
      // Lux exits 1 for a stopped Display as well as for command failures.
      const stopped =
        result.code === 1 && /^Lux repo integration: .+\r?\nDisplay not running at .+$/.test(status)
      if (result.killed || result.truncated || (!stopped && (result.code !== 0 || !status))) {
        ctx.ui.notify('Lux status unavailable. Check PATH and run lux status in this checkout.', 'error')
        return
      }
      ctx.ui.notify(status, stopped ? 'warning' : 'info')
    },
  })
}

lux satisfies (pi: ExtensionAPI) => void
