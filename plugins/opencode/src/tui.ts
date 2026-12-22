import { Plugin } from '@opencode/plugin/tui'
import type { KeymapCommand } from '@opencode/plugin/tui/context'
import { command, Lux, verbs } from './rpc.ts'
import { catalog } from './commands.generated.ts'
import { usage } from './arguments.ts'

const entries = [
  ['lux', 'Show or change Lux checkout integration', true],
  ...verbs.map(verb => [`lux/${verb}`, catalog[verb].title, verb !== 'status' && usage(verb).includes(' ')] as const),
  ['lux/enable', 'Enable Lux in this checkout (local or project)', true],
  ['lux/disable', 'Disable Lux in this checkout (local or project)', true],
] as const

export default Plugin.define({
  id: 'lux.tui',
  setup(ctx) {
    const rpc = ctx.client.rpc(Lux)
    const current = () => {
      const route = ctx.ui.router.current()
      return route.type === 'session' ? route.sessionID : undefined
    }
    ctx.keymap.layer(() => ({ mode: 'global', commands: entries.map(([name, title, acceptsArgs]): KeymapCommand => ({
      id: name.replace('/', '.'), title, group: 'Lux', palette: true,
      slash: { name, ...(acceptsArgs ? { arguments: true } : {}) },
      async run(input?: string) {
        const sessionID = current()
        const warn = (message: string) => ctx.ui.toast.show({ message, variant: 'warning' })
        if (!sessionID) return warn('Open an OpenCode conversation first.')
        let action
        try { action = command(name, input) }
        catch {
          const verb = verbs.find(id => `lux/${id}` === name)
          return warn(verb ? `Usage: ${usage(verb)}` : 'Usage: /lux/status, /lux/ping, /lux/enable or /lux/disable [local|project]')
        }
        try {
          const result = await rpc.run({ sessionID, action }, {
            location: ctx.location ?? ctx.data.location.default(), signal: AbortSignal.timeout(85000),
          })
          if (current() === sessionID) ctx.ui.toast.show({ title: 'Lux', message: result.text,
            variant: result.error ? 'error' : 'info', duration: 6500 })
        } catch {
          if (current() === sessionID) warn('Lux did not answer. Check /lux/status before retrying.')
        }
      },
    })) }))
  },
})
