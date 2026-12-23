/** Present manager results and agent activity in the active OpenCode terminal session. */
import type { Plugin } from '@opencode/plugin/tui'
import { preview } from './preview.ts'
import { activityMessage, operation, type FormattedResult } from './results.ts'

function current(ctx: Plugin.Context, sessionID: string) {
  const route = ctx.ui.router.current()
  return route.type === 'session' && route.sessionID === sessionID
}

const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

function wrap(text: string, width: number) {
  const lines: string[] = []
  let line = ''
  let used = 0
  for (const { segment } of graphemes.segment(text)) {
    // Reserve two cells for non-ASCII graphemes, including joined emoji.
    const cells = /^[ -~]$/.test(segment) ? 1 : 2
    if (segment === '\n' || used + cells > width) {
      lines.push(line)
      line = ''
      used = 0
    }
    if (segment !== '\n') {
      line += segment
      used += cells
    }
  }
  lines.push(line)
  return lines
}

/**
 * Show short confirmations as toasts and page longer replies until dismissed
 * or the conversation changes. Reopen captures locally and show a fallback
 * message if a validated file has since become unavailable.
 */
export async function present(
  ctx: Plugin.Context,
  result: FormattedResult,
  sessionID: string,
): Promise<void> {
  if (!current(ctx, sessionID)) {
    return
  }
  const width = Math.max(8, Math.min(48, ctx.renderer.width - 14))
  const rows = Math.max(1, Math.min(24, ctx.renderer.height - 10))
  const { dialog, toast } = ctx.ui
  if (result.preview && !result.error) {
    let message
    try {
      message = await preview(result.preview, width, Math.max(1, rows - 1))
    } catch {
      message = 'The capture is no longer available for local preview.'
    }
    if (current(ctx, sessionID)) {
      await dialog.alert({ title: 'Lux · Painted frame', message })
    }
    return
  }
  if (!result.error && result.summary.startsWith('integration:')) {
    const preference = /^Lux display preference: ([\w-]{1,24})$/m.exec(result.text)?.[1]
    const display = preference
      ? `\nDisplay: ${preference}`
      : result.text.includes('Display preference unavailable:')
        ? '\nDisplay preference unavailable'
        : ''
    toast.show({ title: 'Lux', message: result.summary + display, variant: 'info', duration: 6500 })
    return
  }
  const lines = wrap(result.text, width)
  const title = result.error ? 'Lux · Error' : 'Lux'
  if (lines.length <= Math.min(3, rows) && (result.error || result.summary === result.text)) {
    toast.show({
      title,
      message: lines.join('\n'),
      variant: result.error ? 'error' : 'success',
      duration: 6500,
    })
    return
  }
  const count = Math.ceil(lines.length / rows)
  for (let i = 0; i < count && current(ctx, sessionID); i++) {
    const page = {
      title: count > 1 ? `${title} · ${i + 1}/${count}` : title,
      message: lines.slice(i * rows, (i + 1) * rows).join('\n'),
    }
    if (i + 1 === count) {
      await dialog.alert(page)
    } else if (!(await dialog.confirm({ ...page, label: { confirm: 'Next', cancel: 'Close' } }))) {
      break
    }
  }
}

/** Subscribe to tool events for activity toasts. The returned function removes all subscriptions. */
export function registerActivityUI(ctx: Plugin.Context) {
  // Failed calls carry no tool name. Remember only current-session Lux verbs,
  // bounded even if a disconnected server never delivers completion events.
  const pending = new Map<string, string>()
  const key = (data: { sessionID: string; assistantMessageID: string; id: string }) =>
    JSON.stringify([data.sessionID, data.assistantMessageID, data.id])
  const start = ctx.data.on('session.tool.input.started', ({ data }) => {
    const name = operation(data.name)
    if (!name || !current(ctx, data.sessionID)) {
      return
    }
    if (pending.size >= 128) {
      pending.delete(pending.keys().next().value!)
    }
    pending.set(key(data), name)
  })
  const failure = ctx.data.on('session.tool.failed', ({ data }) => {
    const name = pending.get(key(data))
    pending.delete(key(data))
    if (name && current(ctx, data.sessionID)) {
      ctx.ui.toast.show({
        title: 'Lux · Agent',
        variant: 'error',
        message: `${name.replaceAll('_', ' ')} failed. See tool details.`,
      })
    }
  })
  const success = ctx.data.on('session.tool.success', ({ data }) => {
    pending.delete(key(data))
    if (!current(ctx, data.sessionID)) {
      return
    }
    const activity = activityMessage(data.metadata?.luxActivity)
    if (activity) {
      ctx.ui.toast.show({
        title: 'Lux · Agent',
        message: activity.message,
        variant: activity.error ? 'error' : 'info',
      })
    }
  })
  return () => {
    start()
    failure()
    success()
    pending.clear()
  }
}
