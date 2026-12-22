import { catalog } from './commands.generated.ts'
import { usage, type Verb } from './arguments.ts'

export const options = ([
  'status', 'ping', 'frame-ls', 'scene-ls', 'scene-inspect', 'scene-show', 'scene-update',
  'display-screenshot', 'display-info', 'topic-recv', 'topic-subscribe', 'topic-unsubscribe',
  'menu-ls', 'event-ls', 'error-ls', 'scene-clear', 'frame-end',
] satisfies Verb[]).map(value => ({ title: usage(value).split(' ')[0]!, value,
  description: catalog[value].title }))

export async function pick(current: () => string | undefined, select: () => Promise<Verb | undefined>) {
  const id = current()
  if (!id) return
  const value = await select()
  return current() === id ? value : undefined
}
