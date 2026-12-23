import { usage, type Verb } from './arguments.ts'
import type { Snapshot } from './rpc.ts'

export const options = ([
  ['status', 'Checkout and display preference'], ['ping', 'Check Display latency'],
  ['frame-ls', 'List shared frames'], ['scene-ls', 'List shared scenes'],
  ['scene-inspect', 'Inspect one of your scenes'], ['scene-show', 'Show a scene from JSON'],
  ['scene-update', 'Patch your scene'], ['display-screenshot', 'Capture the whole display'],
  ['display-info', 'Display details'], ['topic-recv', 'Take the next event'],
  ['topic-subscribe', 'Listen to a topic'], ['topic-unsubscribe', 'Stop listening'],
  ['menu-ls', 'List shared menus'], ['event-ls', 'Recent events'], ['error-ls', 'Recent errors'],
  ['scene-clear', 'Clear your scene'], ['frame-end', 'Close your frame'],
] satisfies [Verb, string][]).map(([value, description]) => ({
  title: usage(value).split(' ')[0]!, value, description,
}))

export type Control = Verb | 'refresh' | 'delivery' | 'layout'

export async function pick(current: () => string | undefined, select: () => Promise<Control | undefined>) {
  const id = current()
  if (!id) return
  const value = await select()
  return current() === id ? value : undefined
}

export function lines(width: number, compact: boolean, state: Snapshot | undefined, seconds: number): string[] {
  const wait = seconds ? `Wait ${seconds}s` : 'Poll'
  const pending = state ? `${state.pending > 999 ? '999+' : state.pending} pending` : 'Not checked'
  const detail = state ? `Hub OK · Display ${state.display === 'ready' ? 'ready' : 'offline'}` : 'Check Hub and Display'
  const title = state ? `Lux · ${state.owner}` : 'Lux'
  if (!compact && width >= 26) {
    return [`${title}  /lux/`, detail, `${pending} · Wake off`, `${wait} · /lux/refresh`]
  }
  return [[`${title} · ${pending} · ${detail} · Wake off · ${wait}`,
    `Lux · ${pending} · ${detail} · Wake off · ${wait}`,
    `Lux · ${pending} · ${detail} · Wake off`,
    `Lux · ${pending} · Wake off`, `Lux ${pending}`, state ? `Lux ${state.pending}` : 'Lux /lux/']
    .find(line => line.length <= width) ?? 'Lux'.slice(0, width)]
}
