import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import test from 'node:test'
import type { Context } from '@opencode/plugin/tui/context'
import type { Sidebar } from '../src/rpc.ts'

// Capture rendered spans and complete status requests out of order.
const modules = new Map([
  [
    'solid-js',
    `export const createSignal = x => [() => x, y => x = y],
    createMemo = f => f, createEffect = f => f(), onCleanup = () => {}`,
  ],
  [
    '@opentui/solid',
    `export const createElement = () => ({}), setProp = () => {},
    insert = (node, read) => node.read = read`,
  ],
])
const hooks = registerHooks({
  resolve(name, context, next) {
    const source = modules.get(name)
    return source
      ? { shortCircuit: true, url: `data:text/javascript,${encodeURIComponent(source)}` }
      : next(name, context)
  },
})
const { panel } = await import('../src/panel.ts')
hooks.deregister()

test('late or failed status reads preserve current titles and cannot reveal a peer’s scenes', async () => {
  let text!: () => string
  let current = 'a'
  const ctx = {
    storage: { memory: () => [{}] },
    renderer: { root: { on() {} } },
    theme: { text: { feedback: { success: {}, warning: {} } } },
    ui: {
      slot({
        append,
        render,
      }: {
        append: string
        render: (input: object) => () => { read: () => { read: () => string }[] }
      }) {
        if (append === 'sidebar.content') {
          const node = render({ sessionID: 'a' })()
          text = () =>
            node
              .read()
              .map((span) => span.read())
              .join('')
        }
        return () => {}
      },
    },
  } as unknown as Context
  const reads: ReturnType<typeof Promise.withResolvers<Sidebar>>[] = []
  const view = panel(
    ctx,
    () => current,
    async () => {
      const request = Promise.withResolvers<Sidebar>()
      reads.push(request)
      return request.promise
    },
  )
  const state: Sidebar = { status: 'connected', wake: true, scenes: ['Checklist'] }
  const fresh = view.changed('a')
  reads[1]!.resolve(state)
  await fresh
  reads[0]!.resolve({ ...state, scenes: ['Old title'] })
  await view.changed('b')
  assert.equal(reads.length, 2)
  const failed = view.changed('a')
  reads[2]!.reject(Error('timeout'))
  await failed
  assert.match(text(), /Checklist/)
  assert.doesNotMatch(text(), /Old title/)
  const stale = view.changed('a')
  current = 'b'
  reads[3]!.resolve({ ...state, scenes: ['Late title'] })
  await stale
  assert.doesNotMatch(text(), /Late title/)
  view.dispose()
})
