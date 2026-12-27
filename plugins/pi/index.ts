import type { ExtensionAPI, ExtensionCommandContext } from '@earendil-works/pi-coding-agent'

import { Scenes, type SceneTool } from './scenes.ts'
import { session } from './session.ts'

type Context = Pick<ExtensionCommandContext, 'cwd'> & {
  ui: Pick<ExtensionCommandContext['ui'], 'notify'>
}

type Host = Pick<ExtensionAPI, 'exec'> & {
  on(
    name: 'session_start' | 'session_shutdown',
    handler: (event: unknown, ctx: Context & { sessionManager: { getSessionId(): string } }) => Promise<void>,
  ): void
  registerTool(tool: SceneTool): void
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
export default function lux(pi: Host, create: typeof session = session): void {
  let current: ReturnType<typeof session> | undefined
  const scenes = new Scenes((): ReturnType<typeof session>['current'] => current?.current)
  scenes.register(pi)
  pi.on(
    'session_start',
    async (_event: unknown, ctx: Context & { sessionManager: { getSessionId(): string } }): Promise<void> => {
      current = create(ctx.cwd, ctx.sessionManager.getSessionId(), (message: string): void =>
        ctx.ui.notify(message, 'info'),
      )
      // A slow Hub must not delay startup. Connection owns cancellation and recovery.
      void current.restore()
    },
  )
  pi.on('session_shutdown', async (): Promise<void> => {
    const previous = current
    current = undefined
    await previous?.stop()
  })
  pi.registerCommand('lux', {
    description: 'Check Lux status, ping the Display, connect or disconnect this conversation',
    async handler(input: string, ctx: Context): Promise<void> {
      const command = input.trim() || 'status'
      if (command.startsWith('scene-') || command.startsWith('topic-')) {
        try {
          ctx.ui.notify(await scenes.command(command), 'info')
        } catch (error) {
          ctx.ui.notify(String(error), 'error')
        }
        return
      }
      if (command === 'connect' || command === 'disconnect') {
        if (!current) return ctx.ui.notify('Lux session unavailable. Reload Pi.', 'error')
        await current.choose(command === 'connect')
        return
      }
      if (command !== 'status' && command !== 'ping') {
        ctx.ui.notify('Usage: /lux status | ping | connect | disconnect', 'warning')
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
