import { z } from 'zod'

/** Placement hint only. A blank pair clears the previous terminal. */
export const origin = z.strictObject({
  terminal: z.string().regex(/^[A-Za-z0-9_.-]{0,128}$/),
  pane: z.string().regex(/^(?:%[0-9]{1,20})?$/),
})
/** Terminal and tmux identifiers for one OpenCode conversation. */
export type TerminalOrigin = z.infer<typeof origin>

/** Read the launching terminal. Never trust a terminal ID with a malformed tmux marker. */
export function terminalOrigin(): TerminalOrigin {
  const parsed = origin.safeParse({
    terminal: process.env.LUX_TERM_SESSION ?? '',
    pane: process.env.TMUX_PANE ?? '',
  })
  return parsed.data ?? { terminal: '', pane: '' }
}
