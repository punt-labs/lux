import { Plugin } from '@opencode/plugin/tui'
import type { KeymapCommand } from '@opencode/plugin/tui/context'
import { command, Lux, verbs, type Selection } from './rpc.ts'
import { catalog } from './commands.generated.ts'
import { usage, type Verb } from './arguments.ts'
import { present, registerActivityUI } from './presentation.ts'
import { options, pick } from './controls.ts'

const entries = [
  ['lux', 'Show or change Lux checkout integration', true],
  ...verbs.map(verb => [`lux/${verb}`, catalog[verb].title, verb !== 'status' && usage(verb).includes(' ')] as const),
  ['lux/enable', 'Enable Lux in this checkout (local or project)', true],
  ['lux/disable', 'Disable Lux in this checkout (local or project)', true],
] as const

const choose: Partial<Record<Verb, Selection>> = {
  'scene-clear': 'scene', 'scene-inspect': 'scene', 'scene-update': 'scene',
  'frame-end': 'frame', 'frame-remove': 'frame', 'topic-unsubscribe': 'topic', 'topic-publish': 'topic',
}

export default Plugin.define({
  id: 'lux.tui',
  setup(ctx) {
    const rpc = ctx.client.rpc(Lux)
    const dispose = registerActivityUI(ctx)
    const waits = new Map<string, AbortController>()
    const current = () => {
      const route = ctx.ui.router.current()
      return route.type === 'session' ? route.sessionID : undefined
    }
    const location = () => ctx.location ?? ctx.data.location.default()
    const warn = (message: string) => ctx.ui.toast.show({ message, variant: 'warning' })
    async function argumentsFor(verb: Verb, sessionID: string): Promise<string | undefined> {
      const kind = choose[verb]
      const title = usage(verb)
      let value = ''
      if (kind) {
        const result = await rpc.choices({ sessionID, kind }, { location: location(), signal: AbortSignal.timeout(20000) })
        if (sessionID !== current()) return
        if (result.names.length) {
          const selected = await ctx.ui.dialog.select({ title, placeholder: `Search ${kind} names`,
            options: [...result.names.map(id => ({ title: JSON.stringify(id), value: JSON.stringify(id) })),
              { title: 'Enter arguments manually', value: '' }] })
          if (sessionID !== current() || selected === undefined) return
          if (selected && verb !== 'scene-update' && verb !== 'topic-publish') return selected
          if (selected) value = selected + ' '
        }
      }
      return ctx.ui.dialog.prompt({ title, description: catalog[verb].title, placeholder: catalog[verb].hint, value })
    }
    ctx.keymap.layer(() => ({ mode: 'global', priority: 100, enabled: () => waits.has(current() ?? ''), commands: [{
      id: 'lux.cancel-receive', title: 'Cancel Lux event wait', bind: 'escape',
      run() {
        const pending = waits.get(current() ?? '')
        if (!pending) return false
        pending.abort()
      },
    }] }))
    const commands = entries.map(([name, title, acceptsArgs]): KeymapCommand => ({
      id: name.replace('/', '.'), title, group: 'Lux', palette: true,
      description: verbs.find(v => `lux/${v}` === name) ? usage(name.slice(4) as Verb) : title,
      slash: { name, ...(acceptsArgs ? { arguments: true } : {}) },
      async run(input?: string) {
        const sessionID = current()
        if (!sessionID) return warn('Open an OpenCode conversation first.')
        const verb = verbs.find(v => `lux/${v}` === name)
        let action
        try {
          if (!input?.trim() && verb && acceptsArgs && catalog[verb].hint.startsWith('<')) {
            input = await argumentsFor(verb, sessionID)
            if (input === undefined || current() !== sessionID) return
          }
          action = command(name, input)
        }
        catch {
          if (sessionID !== current()) return
          return warn(verb ? `Usage: ${usage(verb)}` : 'Usage: /lux/status, /lux/ping, /lux/enable or /lux/disable [local|project]')
        }
        const wait = verb === 'topic-recv' && input?.trim() ? new AbortController() : undefined
        if (wait) {
          if (waits.has(sessionID)) return warn('Already waiting for a Lux event. Escape cancels the wait.')
          waits.set(sessionID, wait)
          ctx.ui.toast.show({ message: 'Waiting for a Lux event. Escape cancels the wait.', variant: 'info' })
        }
        try {
          const deadline = AbortSignal.timeout(85000)
          const result = await rpc.run({ sessionID, action }, {
            location: location(), signal: wait ? AbortSignal.any([wait.signal, deadline]) : deadline,
          })
          if (current() !== sessionID) return
          if (result.unsaved) warn('Lux returned a result but could not save it to the conversation.')
          if (wait) waits.delete(sessionID)
          await present(ctx, result, sessionID)
        } catch {
          if (current() === sessionID) warn(wait?.signal.aborted ? 'Lux event wait cancelled.'
            : 'Lux did not answer. Check /lux/status before retrying.')
        } finally {
          if (wait && waits.get(sessionID) === wait) waits.delete(sessionID)
        }
      },
    }))
    commands.push({ id: 'lux.controls', title: 'Open Lux controls', group: 'Lux', palette: true,
      slash: { name: 'lux/' }, async run() {
        if (!current()) return warn('Open an OpenCode conversation first.')
        const verb = await pick(current, () => ctx.ui.dialog.select<Verb>({ title: 'Lux controls',
          placeholder: 'Search Lux commands', options }))
        if (verb) ctx.keymap.dispatch(`lux.${verb}`)
      } })
    ctx.keymap.layer(() => ({ mode: 'global', commands }))
    return () => {
      for (const wait of waits.values()) wait.abort()
      waits.clear()
      dispose()
    }
  },
})
