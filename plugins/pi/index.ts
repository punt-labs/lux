import type { ExtensionAPI, ExtensionCommandContext } from '@earendil-works/pi-coding-agent'

import { screenshot } from './capture.ts'
import { Scenes, type SceneTool } from './scenes.ts'
import { session } from './session.ts'

type Context = Pick<ExtensionCommandContext, 'cwd'> & {
  ui: Pick<ExtensionCommandContext['ui'], 'notify'>
}

type Completion = { value: string; label: string }
const controls = ['status', 'ping', 'connect', 'disconnect', 'wake', 'wake-on', 'wake-off', 'help']

type Runtime = Context & { ui: Pick<ExtensionCommandContext['ui'], 'setStatus'> } & Pick<
    ExtensionCommandContext,
    'isIdle' | 'hasPendingMessages'
  > & {
    sessionManager: { getSessionId(): string }
  }

type Host = Pick<ExtensionAPI, 'exec' | 'sendMessage' | 'getSessionName'> & {
  on(
    name:
      | 'session_start'
      | 'session_shutdown'
      | 'agent_settled'
      | 'ui_prompt_start'
      | 'ui_prompt_end'
      | 'session_info_changed',
    handler: (event: unknown, ctx: Runtime) => Promise<void>,
  ): void
  registerTool(tool: SceneTool | ReturnType<typeof screenshot>): void
  registerCommand(
    name: string,
    command: {
      description: string
      getArgumentCompletions(prefix: string): Completion[] | null
      handler(input: string, ctx: Context): Promise<void>
    },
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

type Session = ReturnType<typeof session>

/** Report only counts. Never copy shared scene names or message contents into the footer. */
function footer(ctx: Runtime, connection: Session): void {
  const owner = connection.current
  const wake = connection.wake?.status ?? 'off'
  const save = connection.wake?.unsaved ? ' · not saved' : ''
  if (!owner) {
    ctx.ui.setStatus('lux', wake === 'on' || save ? `Lux · disconnected · wake ${wake}${save}` : undefined)
    return
  }
  const count = owner.hub.scenes?.titles.length
  const inventory = count === undefined ? '' : ` · ${count} ${count === 1 ? 'scene' : 'scenes'}`
  ctx.ui.setStatus('lux', `Lux · connected${inventory} · wake ${wake}${save}`)
}

/** Register the native tools once; all state belongs to the active Pi session. */
export default function lux(pi: Host, create: typeof session = session): void {
  let current: ReturnType<typeof session> | undefined
  const scenes = new Scenes((): Session['current'] => current?.current)
  scenes.register(pi)
  pi.registerTool(screenshot((): Session['current'] => current?.current))
  let prompting = false
  let draining: Session | undefined
  pi.on('ui_prompt_start', async (): Promise<void> => {
    prompting = true
  })
  pi.on('ui_prompt_end', async (): Promise<void> => {
    prompting = false
    current?.wake?.promptClosed()
  })
  pi.on('agent_settled', async (event: unknown): Promise<void> => {
    current?.wake?.settled(
      !!event && typeof event === 'object' && 'aborted' in event && event.aborted === true,
    )
  })
  pi.on('session_info_changed', async (): Promise<void> => {
    await current?.refreshTitle()
  })
  pi.on('session_start', async (_event: unknown, ctx: Runtime): Promise<void> => {
    prompting = false
    let observed: Session['current']
    const refresh = (): void => {
      if (current !== connection) return
      const owner = connection.current
      if (owner && owner !== observed) {
        observed = owner
        owner.hub.scenes?.onChange(refresh, owner.lost)
      }
      footer(ctx, connection)
    }
    const connection: Session = create(
      ctx.cwd,
      ctx.sessionManager.getSessionId(),
      (message: string): void => {
        if (draining === connection) {
          // Report a failed final preference write without restoring a retired footer.
          ctx.ui.notify(message, 'warning')
          return
        }
        if (current !== connection) return
        refresh()
        ctx.ui.notify(message, 'info')
      },
      undefined,
      undefined,
      {
        idle: (): boolean => !prompting && ctx.isIdle() && !ctx.hasPendingMessages(),
        send: (text: string): void =>
          pi.sendMessage({ customType: 'lux-input', content: text, display: true }, { triggerTurn: true }),
      },
      (): string | undefined => pi.getSessionName(),
    )
    current = connection
    // A slow Hub must not delay startup. Connection owns cancellation and recovery.
    void current.restore()
  })
  pi.on('session_shutdown', async (_event: unknown, ctx: Runtime): Promise<void> => {
    ctx.ui.setStatus('lux', undefined)
    draining = current
    current = undefined
    try {
      await draining?.stop()
    } finally {
      draining = undefined
    }
  })
  pi.registerCommand('lux', {
    description:
      'Lux connection, scenes, topics and wake / wake-on / wake-off (automatic turns may be billed)',
    getArgumentCompletions(prefix: string): Completion[] | null {
      const matches = [...controls, ...scenes.commands].filter((name: string): boolean =>
        name.startsWith(prefix),
      )
      return matches.length ? matches.map((value: string): Completion => ({ value, label: value })) : null
    },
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
      if (command === 'wake' || command === 'wake-on' || command === 'wake-off') {
        if (!current?.wake) return ctx.ui.notify('Lux session unavailable. Reload Pi.', 'error')
        await current.wake.choose(command === 'wake' ? current.wake.status === 'off' : command === 'wake-on')
        return
      }
      if (command === 'connect' || command === 'disconnect') {
        if (!current) return ctx.ui.notify('Lux session unavailable. Reload Pi.', 'error')
        await current.choose(command === 'connect')
        return
      }
      if (command !== 'status' && command !== 'ping') {
        ctx.ui.notify(
          'Usage: /lux status | ping | connect | disconnect | wake (toggle) | wake-on | wake-off (automatic turns may be billed)\nScenes: scene-show, scene-ls, scene-inspect, scene-update, scene-clear\nTopics: topic-subscribe, topic-unsubscribe, topic-publish, topic-recv. Supply arguments as a JSON object.',
          command === 'help' ? 'info' : 'warning',
        )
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
