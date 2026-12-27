/** Build the terminal command picker and clickable status rows from local state. */
import { usage, type Verb } from './arguments.ts'
import type { Sidebar } from './rpc.ts'
import widthOf from 'string-width'

/** Commands offered in the picker, in display order, with titles from slash syntax. */
export const options = (
  [
    ['status', 'Checkout and display preference'],
    ['ping', 'Check Display latency'],
    ['frame-ls', 'List shared frames'],
    ['scene-ls', 'List shared scenes'],
    ['scene-inspect', 'Inspect one of your scenes'],
    ['scene-show', 'Show a scene from JSON'],
    ['scene-update', 'Patch your scene'],
    ['display-screenshot', 'Capture the whole display'],
    ['display-info', 'Display details'],
    ['topic-recv', 'Take the next event'],
    ['topic-subscribe', 'Listen to a topic'],
    ['topic-unsubscribe', 'Stop listening'],
    ['menu-ls', 'List shared menus'],
    ['event-ls', 'Recent events'],
    ['error-ls', 'Recent errors'],
    ['scene-clear', 'Clear your scene'],
    ['frame-end', 'Close your frame'],
  ] satisfies [Verb, string][]
).map(([value, description]) => ({
  title: usage(value).split(' ')[0]!,
  value,
  description,
}))

/** A Hub command or a terminal action available through the controls dialog. */
export type Control = Verb | 'refresh' | 'delivery' | 'layout' | 'wake' | 'connect' | 'disconnect'

/** Ignore a cancelled choice or one returned while a different conversation is active. */
export async function pick(
  current: () => string | undefined,
  select: () => Promise<Control | undefined>,
) {
  const id = current()
  if (!id) {
    return
  }
  const value = await select()
  return current() === id ? value : undefined
}

type Part = { text: string; bold?: boolean; tone?: 'success' | 'muted' | 'warning' | 'error' }
type Row = { parts: Part[]; action?: 'toggle' | 'wake' | 'enable' | 'connect' | 'controls' }
const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

/**
 * Lay out status and actions in terminal cells. Compact mode shows one row;
 * expanded mode cleans scene titles and wraps them at grapheme boundaries.
 * The sidebar header toggles expansion; the composer header opens controls.
 */
export function rows(width: number, compact: boolean, state?: Sidebar, aside = true): Row[] {
  const status = state?.status
  const count = state?.scenes.length ?? 0
  const label = count === 1 ? '1 scene' : `${count} scenes`
  const connected = status === 'connected'
  const summary =
    state?.delivery === 'denied'
      ? 'delivery denied'
      : connected
        ? `${count ? label : 'idle'}${state?.wake ? ' · wake' : state?.wakeRequested ? ' · wake paused' : ''}`
        : status === 'offline'
          ? 'display offline'
          : (status ?? '…')
  const title = `${aside ? (compact ? '▶ ' : '▼ ') : ''}Lux`
  const header: Row = {
    action: aside ? 'toggle' : 'controls',
    parts: [{ text: title.slice(0, width), bold: true }],
  }
  if (compact) {
    const suffix = [` (${summary})`, ` ${connected ? count : '!'}`].find(
      (s) => widthOf(title + s) <= width,
    )
    if (suffix) {
      header.parts.push({
        text: suffix,
        tone: status === 'offline' || status === 'disconnected' ? 'error' : 'muted',
      })
    }
    return [header]
  }
  const result: Row[] = [header]
  if (!state) {
    return result
  }
  function pair(parts: Part[], action?: Row['action']) {
    const command = `/lux/${action}`
    const gap = width - widthOf(parts.map((p) => p.text).join('')) - command.length
    if (action && gap > 0) {
      parts.push({ text: ' '.repeat(gap) + command, tone: 'muted' })
    }
    result.push({ parts, action })
  }
  const disabled = status === 'disabled'
  const name =
    status === 'permission'
      ? 'Allow Lux ping'
      : status === 'reconnecting'
        ? 'Reconnecting…'
        : connected
          ? 'Connected'
          : disabled
            ? 'Disabled'
            : status === 'offline'
              ? 'Display offline'
              : 'Disconnected'
  pair(
    [
      { text: '• ', tone: connected ? 'success' : disabled ? 'muted' : 'error' },
      { text: name.slice(0, Math.max(0, width - 2)), bold: true },
    ],
    connected ? undefined : disabled ? 'enable' : 'connect',
  )
  if (connected || status === 'offline' || state.wakeRequested) {
    pair(
      [
        {
          text: (state.wake
            ? '  Wake on'
            : state.wakeRequested
              ? width < 18
                ? '  Wake paused'
                : '  Wake on · paused'
              : '  Wake off'
          ).slice(0, width),
          tone: state.wake ? 'warning' : 'muted',
        },
      ],
      'wake',
    )
  }
  if (state.delivery) {
    const full = `  Delivery ${state.delivery}`
    const compact = `  ${state.delivery.charAt(0).toUpperCase()}${state.delivery.slice(1)}`
    pair([{ text: (full.length > width ? compact : full).slice(0, width), tone: 'warning' }])
  }
  if (!connected && status !== 'offline') {
    return result
  }
  result.push({
    parts: [{ text: `  ${count ? label : 'No scenes'}`.slice(0, width), tone: 'muted' }],
  })
  for (const raw of state.scenes) {
    const clean = raw.replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, ' ').trim() || 'Untitled'
    let line = '    '
    let used = 4
    for (const { segment } of graphemes.segment(clean)) {
      const size = widthOf(segment)
      if (used + size > width) {
        result.push({ parts: [{ text: line }] })
        line = '    '
        used = 4
      }
      line += segment
      used += size
    }
    result.push({ parts: [{ text: line }] })
  }
  return result
}
