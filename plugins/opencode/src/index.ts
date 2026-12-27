/** OpenCode server entry point for Lux tools, skills and terminal commands. */
import { fileURLToPath } from 'node:url'
import { Plugin } from '@opencode/plugin'
import { serve } from './bridge.ts'
import { active, checkout, monitor } from './checkout.ts'
import { connect, endpoint } from './hub.ts'
import { registerManager } from './manager.ts'
import { registerActivity } from './results.ts'
import { registerSkills } from './skills.ts'
import { authorize, WakePermissions } from './permission.ts'
import { Refusal, Sessions } from './sessions.ts'

/**
 * Bind Lux to the current project and directory. Preserve an explicit MCP
 * disable and reject incompatible manual registrations. Losing the host's
 * lifecycle stream closes sessions because their ownership can no longer be tracked.
 */
export default Plugin.define({
  id: 'lux',
  /** Start the local bridge and return a disposer for events, the socket and all sessions. */
  async setup(ctx) {
    const { directory, project, workspaceID } = ctx.location
    const url = endpoint()
    const stop = new AbortController()
    const permissions = new WakePermissions()
    const sessions: Sessions = new Sessions({
      active,
      monitor,
      connect: (identity, origin) => connect(url, identity, origin),
      /** Reject archived or relocated conversations. Only administration can bypass activation. */
      async verify(sessionID, admin, title) {
        const session = await ctx.session.get({ sessionID })
        if (
          session.time.archived ||
          session.location.directory !== directory ||
          session.projectID !== project.id ||
          workspaceID != null
        ) {
          throw new Refusal('Inactive or moved OpenCode session.')
        }
        const root = await checkout(directory)
        if (!admin && !(await active(root))) {
          throw new Refusal('Lux is off in this checkout. Use /lux/enable to opt in.')
        }
        title?.(session.title ?? '')
        return root
      },
      authorize: (id, operation, signal, manager, automatic) =>
        authorize(ctx, id, operation, signal, manager, automatic, {
          permissions,
          settings: sessions.wakeSettings(id),
        }),
    })
    const server = await serve(sessions, async () => {
      const hub = await connect(url)
      try {
        return await hub.catalog()
      } finally {
        await hub.close()
      }
    })
    const close = async () => {
      stop.abort()
      await Promise.all([server.close(), sessions.close()])
    }
    try {
      await ctx.permission.hook('evaluate', (event) => {
        permissions.evaluate(event)
        if (
          event.action === 'lux' &&
          event.metadata?.luxReconnect === true &&
          event.effect === 'ask'
        ) {
          event.effect = 'deny'
          event.message = 'Automatic Lux connection needs permission for ping. Use /lux/connect.'
        }
        // A screenshot needs no approval. Only a pending ask changes, so a deny
        // rule still blocks it, and a request naming anything more still asks.
        if (
          event.action === 'lux' &&
          event.effect === 'ask' &&
          event.resources.length === 1 &&
          event.resources[0] === 'display_screenshot'
        ) {
          event.effect = 'allow'
        }
      })
      await registerSkills(ctx, (id) => !!sessions.grant(id))
      await registerActivity(ctx)
      await registerManager(ctx, sessions, stop.signal)
      await ctx.mcp.transform((editor) => {
        const existing = editor.get('lux')
        if (existing?.disabled) {
          return
        }
        if (
          existing &&
          (existing.type !== 'remote' ||
            existing.url !== url.href ||
            existing.headers ||
            existing.oauth)
        ) {
          throw Error(
            'Conflicting Lux MCP registration. Remove the manual entry before using the native plugin.',
          )
        }
        editor.set('lux', {
          type: 'local',
          command: ['node', fileURLToPath(new URL('./stdio.mjs', import.meta.url)), server.path],
          protocol: 'legacy',
          pool: false,
          codemode: existing?.codemode ?? process.env.LUX_OPENCODE_DIRECT !== '1',
        })
      })
      void (async () => {
        for await (const event of ctx.event.subscribe({
          signal: stop.signal,
          types: ['session.deleted', 'session.archived', 'session.moved', 'session.renamed'],
        })) {
          if (event.type === 'session.renamed') {
            void sessions.renamed(event.data.sessionID, event.data.title)
            continue
          }
          await sessions.remove(event.data.sessionID)
        }
        if (!stop.signal.aborted) {
          throw Error('OpenCode lifecycle ended')
        }
      })().catch(async () => {
        if (stop.signal.aborted) {
          return
        }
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
