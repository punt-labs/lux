import { fileURLToPath } from 'node:url'
import { Plugin } from '@opencode/plugin'
import { serve } from './bridge.ts'
import { active, checkout, monitor } from './checkout.ts'
import { connect, endpoint } from './hub.ts'
import { Lux, operation } from './rpc.ts'
import { authorize } from './permission.ts'
import { Refusal, Sessions } from './sessions.ts'

export default Plugin.define({
  id: 'lux',
  async setup(ctx) {
    const { directory, project, workspaceID } = ctx.location
    const url = endpoint()
    const stop = new AbortController()
    const sessions = new Sessions({
      active,
      monitor,
      connect: identity => connect(url, identity),
      async verify(sessionID, admin) {
        const session = await ctx.session.get({ sessionID })
        if (session.time.archived || session.location.directory !== directory ||
            session.projectID !== project.id || workspaceID != null) {
          throw new Refusal('Inactive or moved OpenCode session.')
        }
        const root = await checkout(directory)
        if (!admin && !await active(root)) {
          throw new Refusal('Lux is off in this checkout. Use /lux/enable to opt in.')
        }
        return root
      },
      authorize: (id, operation, signal, manager) => authorize(ctx, id, operation, signal, manager),
    })
    const server = await serve(sessions, async () => {
      const hub = await connect(url)
      try { return await hub.catalog() } finally { await hub.close() }
    })
    const close = async () => {
      stop.abort()
      await Promise.all([server.close(), sessions.close()])
    }
    try {
      await ctx.rpc.register(Lux, {
        async run({ sessionID, action }, { signal }) {
          try {
            const { name, args } = operation(action)
            if (name === 'display_info' && args.part === 'mode') args.repo = await checkout(directory)
            const result = await sessions.call(sessionID, name, args, signal, true)
            const text = result.content.map(block => block.type === 'text' ? block.text : '').join('\n')
            return { text, error: Boolean(result.isError || text.startsWith('error:')) }
          } catch (error) {
            return { text: error instanceof Refusal ? error.message : 'Lux unavailable. Check lux doctor.', error: true }
          }
        },
      })
      await ctx.mcp.transform(editor => {
        const existing = editor.get('lux')
        if (existing?.disabled) return
        if (existing && (existing.type !== 'remote' || existing.url !== url.href || existing.headers || existing.oauth)) {
          throw Error('Conflicting Lux MCP registration. Remove the manual entry before using the native plugin.')
        }
        editor.set('lux', {
          type: 'local', command: ['node', fileURLToPath(new URL('./stdio.mjs', import.meta.url)), server.path],
          protocol: 'legacy', pool: false, codemode: existing?.codemode ?? process.env.LUX_OPENCODE_DIRECT !== '1',
        })
      })
      void (async () => {
        for await (const event of ctx.event.subscribe({ signal: stop.signal,
          types: ['session.deleted', 'session.archived', 'session.moved'] })) {
          await sessions.remove(event.data.sessionID)
        }
        if (!stop.signal.aborted) throw Error('OpenCode lifecycle ended')
      })().catch(async () => {
        if (stop.signal.aborted) return
        console.warn('Lux: OpenCode lifecycle unavailable. Reload the plugin.')
        await sessions.close()
      })
      return close
    } catch (error) {
      await close()
      throw error
    }
  },
})
