import { randomUUID } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { Plugin } from '@opencode/plugin'
import { serve } from './bridge.ts'
import { active, checkout } from './checkout.ts'
import { connect, endpoint } from './hub.ts'
import { Refusal, Sessions } from './sessions.ts'

export default Plugin.define({
  id: 'lux',
  async setup(ctx) {
    const { directory, project, workspaceID } = ctx.location
    const url = endpoint()
    const stop = new AbortController()
    const sessions = new Sessions({
      connect: () => connect(url),
      async verify(sessionID, admin) {
        const session = await ctx.session.get({ sessionID })
        if (session.time.archived || session.location.directory !== directory ||
            session.projectID !== project.id || workspaceID != null) {
          throw new Refusal('Inactive or moved OpenCode session.')
        }
        const root = await checkout(directory)
        if (!admin && !await active(root)) {
          await sessions.reset()
          throw new Refusal('Lux is off in this checkout. Use /lux/enable to opt in.')
        }
        return root
      },
      async authorize(sessionID, operation, signal) {
        const token = randomUUID()
        const cancel = async () => {
          const prompts = await ctx.permission.list({ sessionID })
          const prompt = prompts.find(p => p.action === 'lux' && p.metadata?.token === token)
          if (prompt) await ctx.permission.reply({ sessionID, requestID: prompt.id, decision: 'reject' })
        }
        const abort = () => { void cancel().catch(() => console.warn('Lux: permission cancellation failed.')) }
        signal.addEventListener('abort', abort, { once: true })
        try {
          await ctx.permission.assert({ sessionID, action: 'lux', resources: [operation], metadata: { token } })
        } catch { throw new Refusal('OpenCode denied the Lux operation.') }
        finally { signal.removeEventListener('abort', abort) }
      },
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
