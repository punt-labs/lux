import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { registerHooks } from 'node:module'
import test from 'node:test'
import type { Context } from '@opencode/plugin/tui/context'
import type { Sidebar } from '../src/rpc.ts'

// Use Solid's client runtime for reactive layout and real cleanup. Only the
// native renderer is replaced: keep its text spans and mouse handlers.
const renderer = `export const createElement = () => ({}),
  setProp = (node,key,value) => node[key] = value,
  insert = (node, read) => node.read = read`
const hooks = registerHooks({
  resolve(name, context, next) {
    if (name === 'solid-js') {
      return next('solid-js/dist/solid.js', context)
    }
    if (name === 'solid-js/store') {
      return next('solid-js/store/dist/store.js', context)
    }
    return name === '@opentui/solid'
      ? { shortCircuit: true, url: `data:text/javascript,${encodeURIComponent(renderer)}` }
      : next(name, context)
  },
})
const { createRoot, createSignal } = await import('solid-js')
const { createMutable } = await import('solid-js/store')
const { panel } = await import('../src/panel.ts')
hooks.deregister()

test('late or failed status reads preserve current titles and cannot reveal a peer’s scenes', async () => {
  let text!: () => string
  let current = 'a'
  const ctx = {
    storage: { memory: () => [{}] },
    renderer: { root: new EventEmitter() },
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
  const { view, cleanup } = createRoot((cleanup) => ({
    cleanup,
    view: panel(
      ctx,
      () => current,
      async () => {
        const request = Promise.withResolvers<Sidebar>()
        reads.push(request)
        return request.promise
      },
    ),
  }))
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
  cleanup()
})

type TextNode = {
  width: number
  height: number
  y: number
  isDestroyed: boolean
  read: () => { read: () => string }[]
  onMouseDown: (event: { button: number; y: number }) => void
}
type Slot = { append: string; render: (input: { sessionID: string }) => () => TextNode | null }

test('sidebar mouse targets follow measured rows and restore the composer when unmounted', async () => {
  const root = new EventEmitter()
  const dispatched: string[] = []
  const prefs = createMutable<Record<string, { compact: boolean; seconds: number }>>({})
  const slots = new Map<string, Slot>()
  const mounted = new Map<string, () => void>()
  const [current, route] = createSignal('owner')
  const ctx = {
    storage: { memory: () => [prefs, (update: (draft: typeof prefs) => void) => update(prefs)] },
    renderer: { root, width: 90 },
    theme: { text: { feedback: { success: {}, warning: {}, error: {} } } },
    keymap: { dispatch: (id: string) => dispatched.push(id) },
    ui: {
      slot: (slot: Slot) => {
        slots.set(slot.append, slot)
        return () => {
          mounted.get(slot.append)?.()
          slots.delete(slot.append)
        }
      },
    },
  } as unknown as Context
  const mount = (name: string) => {
    const slot = slots.get(name)
    assert.ok(slot)
    return createRoot((dispose) => {
      mounted.set(name, dispose)
      return slot.render({ sessionID: 'owner' })
    })
  }
  const text = (node: TextNode) =>
    node
      .read()
      .map((span) => span.read())
      .join('')
  const click = (node: TextNode, row: number, button = 0) =>
    node.onMouseDown({ button, y: node.y + row })
  let status: Sidebar['status'] = 'connected'
  const reads: AbortSignal[] = []
  const { view, cleanup } = createRoot((cleanup) => ({
    cleanup,
    view: panel(ctx, current, async (_id, signal) => {
      reads.push(signal)
      return { status, wake: true, scenes: ['Owner checklist'] }
    }),
  }))
  try {
    await view.changed('owner')
    assert.equal(view.waking(), 'owner')
    const footer = mount('session.composer.top')
    assert.ok(footer())
    const sidebar = mount('sidebar.content')
    const node = sidebar()
    assert.ok(node)
    assert.equal(footer(), null)
    assert.equal(root.listenerCount('layout-changed'), 1)
    node.y = 8
    view.set('owner', { seconds: 30 })
    view.set('peer', { seconds: 60 })
    assert.deepEqual(view.preference('peer'), { compact: false, seconds: 0 })
    assert.match(text(node), /Owner checklist/)
    click(node, 2, 1)
    click(node, 1)
    click(node, 50)
    click(node, 2)
    assert.deepEqual(dispatched, ['lux.wake'])
    click(node, 0)
    assert.deepEqual(view.preference('owner'), { compact: true, seconds: 30 })
    assert.doesNotMatch(text(node), /checklist/)
    assert.equal(node.height, 1)
    click(node, 0)
    const resize = (width: number) => {
      node.width = width
      root.emit('layout-changed')
      return text(node)
    }
    assert.doesNotMatch(resize(15.9), /checklist/)
    assert.equal(node.height, 1)
    assert.equal(view.preference('owner').compact, false)
    assert.match(resize(32), /Owner checklist/)
    assert.equal(node.height, 5)
    assert.match(resize(0), /Owner checklist/)
    node.isDestroyed = true
    assert.match(resize(10), /Owner checklist/)
    node.isDestroyed = false
    for (status of ['disabled', 'disconnected'] as const) {
      await view.changed('owner')
      click(node, 1)
    }
    assert.deepEqual(dispatched, ['lux.wake', 'lux.enable', 'lux.connect'])
    mounted.get('sidebar.content')?.()
    const bar = footer()
    assert.ok(bar)
    bar.y = 22
    click(bar, 0)
    assert.equal(dispatched.at(-1), 'lux.controls')
    assert.equal(root.listenerCount('layout-changed'), 1)
    route('peer')
    assert.equal(footer(), null)
    assert.equal(view.waking(), undefined)
    click(bar, 0)
    assert.equal(dispatched.length, 4)
    assert.equal(root.listenerCount('layout-changed'), 0)
  } finally {
    view.dispose()
    cleanup()
  }
  assert.equal(slots.size, 0)
  assert.equal(reads.at(-1)?.aborted, true)
  const count = reads.length
  await view.changed('peer')
  assert.equal(reads.length, count)
})
