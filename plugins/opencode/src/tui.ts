/** OpenCode terminal entry point for Lux slash commands, controls and conversation status. */
import { Plugin } from '@opencode/plugin/tui'
import type { KeymapCommand } from '@opencode/plugin/tui/context'
import { command, Lux, verbs, type Selection } from './rpc.ts'
import { catalog } from './commands.generated.ts'
import { usage, type Verb } from './arguments.ts'
import { present, registerActivityUI } from './presentation.ts'
import { options, pick, type Control } from './controls.ts'
import { panel } from './panel.ts'
import { Reconnect } from './reconnect.ts'
import { terminalOrigin } from './origin.ts'

const entries = [
  ['lux', 'Show or change Lux checkout integration', true],
  ...verbs.map(
    (verb) =>
      [`lux/${verb}`, catalog[verb].title, verb !== 'status' && usage(verb).includes(' ')] as const,
  ),
  ['lux/enable', 'Enable Lux in this checkout (local or project)', true],
  ['lux/disable', 'Disable Lux in this checkout (local or project)', true],
] as const

const choose: Partial<Record<Verb, Selection>> = {
  'scene-clear': 'scene',
  'scene-inspect': 'scene',
  'scene-update': 'scene',
  'frame-end': 'frame',
  'frame-remove': 'frame',
  'topic-unsubscribe': 'topic',
  'topic-publish': 'topic',
}

/**
 * Route commands through the server's manager RPCs. Keep receive waits and
 * display preferences per conversation so Escape targets the visible wait.
 */
export default Plugin.define({
  id: 'lux.tui',
  /** Mount the terminal controls and return cleanup for waits, panels and event listeners. */
  setup(ctx) {
    const rpc = ctx.client.rpc(Lux)
    const origin = terminalOrigin()
    const dispose = registerActivityUI(ctx)
    const waits = new Map<string, AbortController>()
    const current = () => {
      const route = ctx.ui.router.current()
      return route.type === 'session' ? route.sessionID : undefined
    }
    const location = () => ctx.location ?? ctx.data.location.default()
    const [profile, saveProfile] = ctx.storage.store<{ id?: string }>('connection-profile', {
      initial: {},
    })
    const manual = new Map<string, AbortController>()
    const reconnect = new Reconnect(
      current,
      (sessionID, signal) =>
        rpc.connect(
          { sessionID, profile: profile.id, automatic: true, origin },
          { location: location(), signal },
        ),
      (id) => {
        void view.changed(id)
      },
    )
    let entering = true
    const view = panel(
      ctx,
      current,
      async (sessionID, signal) => {
        let state
        try {
          state = await rpc.sidebar(
            { sessionID, origin, selected: entering },
            { location: location(), signal },
          )
          if (!signal.aborted && current() === sessionID) {
            entering = false
          }
        } catch (error) {
          if (!profile.id || manual.has(sessionID) || signal.aborted) {
            throw error
          }
          state = { status: 'disconnected' as const, wake: false, scenes: [] }
        }
        return state.delivery !== 'paused' &&
          (profile.id || state.wakeRequested || state.delivery === 'retrying') &&
          !manual.has(sessionID) &&
          !signal.aborted
          ? reconnect.observe(sessionID, state)
          : state
      },
      () => {
        entering = true
        reconnect.reset()
      },
    )
    const refreshConnection = () => {
      reconnect.reset()
      const id = current()
      if (id) {
        void view.changed(id)
      }
    }
    const online = ctx.data.on('server.connected', refreshConnection)
    const reloaded = ctx.data.on('location.shutdown', refreshConnection)
    const transport = ctx.data.on('mcp.status.changed', (event) => {
      if (event.data.server === 'lux') {
        refreshConnection()
      }
    })
    const updates = rpc.events.on('changed', ({ data }) => {
      void view.changed(data.sessionID)
    })
    const unsubscribe = rpc.events.on('inbox', ({ data }) => {
      void view.changed(data.sessionID)
    })
    const warn = (message: string) => ctx.ui.toast.show({ message, variant: 'warning' })
    async function argumentsFor(verb: Verb, sessionID: string): Promise<string | undefined> {
      const kind = choose[verb]
      const title = usage(verb)
      let value = ''
      if (kind) {
        const result = await rpc.choices(
          { sessionID, kind },
          { location: location(), signal: AbortSignal.timeout(20000) },
        )
        if (sessionID !== current()) {
          return
        }
        if (result.error) {
          warn(result.error)
          return
        }
        if (result.names.length) {
          const selected = await ctx.ui.dialog.select({
            title,
            placeholder: `Search ${kind} names`,
            options: [
              ...result.names.map((id) => ({
                title: JSON.stringify(id),
                value: JSON.stringify(id),
              })),
              { title: 'Enter arguments manually', value: '' },
            ],
          })
          if (sessionID !== current() || selected === undefined) {
            return
          }
          if (selected && verb !== 'scene-update' && verb !== 'topic-publish') {
            return selected
          }
          if (selected) {
            value = selected + ' '
          }
        }
      }
      return ctx.ui.dialog.prompt({
        title,
        description: catalog[verb].title,
        placeholder: catalog[verb].hint,
        value,
      })
    }
    ctx.keymap.layer(() => ({
      mode: 'global',
      priority: 100,
      enabled: () => waits.has(current() ?? ''),
      commands: [
        {
          id: 'lux.cancel-receive',
          title: 'Cancel Lux event wait',
          bind: 'escape',
          /** Pass Escape through when the current conversation has no receive to cancel. */
          run() {
            const pending = waits.get(current() ?? '')
            if (!pending) {
              return false
            }
            pending.abort()
          },
        },
      ],
    }))
    const commands = entries.map(
      ([name, title, acceptsArgs]): KeymapCommand => ({
        id: name.replace('/', '.'),
        title,
        group: 'Lux',
        palette: true,
        description: verbs.find((v) => `lux/${v}` === name) ? usage(name.slice(4) as Verb) : title,
        slash: { name, ...(acceptsArgs ? { arguments: true } : {}) },
        /** Prompt for missing required arguments and suppress late results after a conversation switch. */
        async run(input?: string) {
          const sessionID = current()
          if (!sessionID) {
            return warn('Open an OpenCode conversation first.')
          }
          const verb = verbs.find((v) => `lux/${v}` === name)
          let action
          try {
            if (!input?.trim() && verb && acceptsArgs && catalog[verb].hint.startsWith('<')) {
              input = await argumentsFor(verb, sessionID)
              if (input === undefined || current() !== sessionID) {
                return
              }
            }
            if (verb === 'topic-recv' && !input?.trim() && view.preference(sessionID).seconds) {
              input = String(view.preference(sessionID).seconds)
            }
            action = command(name, input)
          } catch {
            if (sessionID !== current()) {
              return
            }
            return warn(
              verb
                ? `Usage: ${usage(verb)}`
                : 'Usage: /lux/status, /lux/ping, /lux/enable or /lux/disable [local|project]',
            )
          }
          const wait = verb === 'topic-recv' && input?.trim() ? new AbortController() : undefined
          if (wait) {
            if (waits.has(sessionID)) {
              return warn('Already waiting for a Lux event. Escape cancels the wait.')
            }
            waits.set(sessionID, wait)
            ctx.ui.toast.show({
              message: 'Waiting for a Lux event. Escape cancels the wait.',
              variant: 'info',
            })
          }
          try {
            const deadline = AbortSignal.timeout(85000)
            const result = await rpc.run(
              { sessionID, action, origin },
              {
                location: location(),
                signal: wait ? AbortSignal.any([wait.signal, deadline]) : deadline,
              },
            )
            if (current() !== sessionID) {
              return
            }
            if (verb === 'topic-recv' || name === 'lux' || 'scope' in action || result.error) {
              void view.changed(sessionID)
            }
            if (result.unsaved) {
              warn('Lux returned a result but could not save it to the conversation.')
            }
            if (wait) {
              waits.delete(sessionID)
            }
            await present(ctx, result, sessionID)
          } catch {
            if (current() === sessionID) {
              warn(
                wait?.signal.aborted
                  ? 'Lux event wait cancelled.'
                  : 'Lux did not answer. Check /lux/status before retrying.',
              )
            }
          } finally {
            if (wait && waits.get(sessionID) === wait) {
              waits.delete(sessionID)
            }
          }
        },
      }),
    )
    for (const [verb, enabled, title] of [
      ['wake', 'toggle', 'Toggle automatic Lux turns'],
      ['wake-on', true, 'Enable automatic Lux turns (model charges may apply)'],
      ['wake-off', false, 'Turn off automatic Lux turns'],
    ] as const) {
      commands.push({
        id: `lux.${verb}`,
        title,
        group: 'Lux',
        palette: true,
        slash: { name: `lux/${verb}` },
        /** Toggle consent and refresh the panel even after a timeout. */
        async run() {
          const sessionID = current()
          if (!sessionID) {
            return warn('Open an OpenCode conversation first.')
          }
          try {
            const result = await rpc.wake(
              { sessionID, enabled },
              { location: location(), signal: AbortSignal.timeout(45000) },
            )
            if (current() !== sessionID) {
              return
            }
            if (result.error) {
              return warn(result.error)
            }
            ctx.ui.toast.show({
              variant: 'info',
              message: result.enabled ? 'Lux wake on · Model charges may apply' : 'Lux wake off',
            })
          } catch {
            if (current() === sessionID) {
              warn('Lux wake did not answer. Check the sidebar.')
            }
          } finally {
            void view.changed(sessionID)
          }
        },
      })
    }
    commands.push({
      id: 'lux.connect',
      title: 'Connect to Lux and remember this checkout',
      group: 'Lux',
      palette: true,
      slash: { name: 'lux/connect' },
      /** Check reachability and explain how to recover a disabled checkout. */
      async run() {
        const sessionID = current()
        if (!sessionID) {
          return warn('Open an OpenCode conversation first.')
        }
        manual.get(sessionID)?.abort()
        reconnect.reset()
        const attempt = new AbortController()
        manual.set(sessionID, attempt)
        try {
          if (!profile.id) {
            await saveProfile((draft) => {
              draft.id ??= crypto.randomUUID()
            })
          }
          if (attempt.signal.aborted || !profile.id) {
            return
          }
          const state = await rpc.connect(
            { sessionID, profile: profile.id, origin },
            {
              location: location(),
              signal: AbortSignal.any([attempt.signal, AbortSignal.timeout(45000)]),
            },
          )
          if (current() !== sessionID || attempt.signal.aborted) {
            return
          }
          if (state.status === 'connected') {
            ctx.ui.toast.show({ variant: 'info', message: 'Lux connected' })
          } else {
            warn(
              state.status === 'disabled'
                ? 'Use /lux/enable first.'
                : 'Check the Lux Display with /lux/ping.',
            )
          }
        } catch {
          if (current() === sessionID && !attempt.signal.aborted) {
            warn('Check /lux/status, the Hub and permissions for ping and scene_ls.')
          }
        } finally {
          if (manual.get(sessionID) === attempt) {
            manual.delete(sessionID)
            void view.changed(sessionID)
          }
        }
      },
    })
    commands.push({
      id: 'lux.disconnect',
      title: 'Disconnect Lux and stop automatic connection',
      group: 'Lux',
      palette: true,
      slash: { name: 'lux/disconnect' },
      /** Cancel recovery before releasing the current session. */
      async run() {
        const sessionID = current()
        if (!sessionID) {
          return warn('Open an OpenCode conversation first.')
        }
        manual.get(sessionID)?.abort()
        reconnect.reset()
        const attempt = new AbortController()
        manual.set(sessionID, attempt)
        try {
          await rpc.disconnect(
            { sessionID, profile: profile.id },
            {
              location: location(),
              signal: AbortSignal.any([attempt.signal, AbortSignal.timeout(15000)]),
            },
          )
          if (current() === sessionID && manual.get(sessionID) === attempt) {
            ctx.ui.toast.show({ variant: 'info', message: 'Lux disconnected' })
          }
        } catch {
          if (current() === sessionID && manual.get(sessionID) === attempt) {
            warn(
              'Lux could not confirm disconnect. Unsaved settings retry automatically. Restarting before they save may restore the prior choice.',
            )
          }
        } finally {
          if (manual.get(sessionID) === attempt) {
            manual.delete(sessionID)
            void view.changed(sessionID)
          }
        }
      },
    })
    commands.push({
      id: 'lux.refresh',
      title: 'Refresh Lux status and pending count',
      group: 'Lux',
      palette: true,
      slash: { name: 'lux/refresh' },
      /** Request an explicit queue count without taking an event. */
      async run() {
        const sessionID = current()
        if (!sessionID) {
          return warn('Open an OpenCode conversation first.')
        }
        try {
          const status = await rpc.snapshot(
            { sessionID },
            { location: location(), signal: AbortSignal.timeout(45000) },
          )
          if (current() === sessionID) {
            ctx.ui.toast.show({
              variant: 'info',
              message: `Display ${status.display} · ${status.pending} pending`,
            })
          }
        } catch {
          if (current() === sessionID) {
            warn('Check Lux activation and permissions for ping and session_ls.')
          }
        } finally {
          void view.changed(sessionID)
        }
      },
    })
    commands.push({
      id: 'lux.controls',
      title: 'Open Lux controls',
      group: 'Lux',
      palette: true,
      slash: { name: 'lux/' },
      /** Apply local preferences directly and dispatch other choices by command ID. */
      async run() {
        const id = current()
        if (!id) {
          return warn('Open an OpenCode conversation first.')
        }
        const pref = view.preference(id)
        const verb = await pick(current, () =>
          ctx.ui.dialog.select<Control>({
            title: 'Lux controls',
            placeholder: 'Search Lux commands',
            options: [
              {
                title: 'Refresh status',
                value: 'refresh',
                description: 'Check Hub, Display and pending count',
              },
              {
                title: 'Delivery preferences',
                value: 'delivery',
                description: 'Manual receive timeout',
              },
              { title: pref.compact ? 'Expand sidebar' : 'Collapse sidebar', value: 'layout' },
              {
                title: '/lux/connect',
                value: 'connect',
                description: 'Check the Display and reload scenes',
              },
              {
                title: '/lux/disconnect',
                value: 'disconnect',
                description: 'Stop automatic connections for this checkout',
              },
              {
                title: '/lux/wake',
                value: 'wake',
                description: view.waking() === id ? 'Wake on' : 'Wake off',
              },
              ...options,
            ],
          }),
        )
        if (!verb || current() !== id) {
          return
        }
        if (verb === 'layout') {
          return view.set(id, { compact: !pref.compact })
        }
        if (verb === 'delivery') {
          const seconds = await ctx.ui.dialog.select({
            title: `Manual receive · Wake ${view.waking() === id ? 'on' : 'off'}`,
            current: pref.seconds,
            options: [0, 10, 30, 60].map((value) => ({
              value,
              title: value ? `Wait up to ${value} seconds` : 'Poll once',
              description: 'Default for /lux/topic-recv',
            })),
          })
          if (seconds !== undefined) {
            view.set(id, { seconds })
          }
          return
        }
        ctx.keymap.dispatch(`lux.${verb}`)
      },
    })
    ctx.keymap.layer(() => ({ mode: 'global', commands }))
    return () => {
      for (const wait of waits.values()) {
        wait.abort()
      }
      waits.clear()
      for (const attempt of manual.values()) {
        attempt.abort()
      }
      manual.clear()
      online()
      reloaded()
      transport()
      reconnect.dispose()
      unsubscribe()
      updates()
      view.dispose()
      dispose()
    }
  },
})
