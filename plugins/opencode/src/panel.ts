import { createElement, insert, setProp } from '@opentui/solid'
import type { Context } from '@opencode/plugin/tui/context'
import { createEffect, createMemo, createSignal, onCleanup, type JSX } from 'solid-js'
import { lines } from './controls.ts'
import type { Snapshot } from './rpc.ts'

export function panel(ctx: Context, current: () => string | undefined) {
  const [sidebar, setSidebar] = createSignal<string>()
  const [checked, setChecked] = createSignal<{ id: string, state: Snapshot }>()
  const [prefs, change] = ctx.storage.memory<Record<string, { compact: boolean, seconds: number }>>(
    'lux.display', { initial: {} })
  const preference = (id: string) => prefs[id] ?? { compact: false, seconds: 0 }
  let timer: ReturnType<typeof setTimeout> | undefined
  let active: AbortController | undefined
  function invalidate() {
    clearTimeout(timer)
    active?.abort()
    active = undefined
    setChecked(undefined)
  }
  // One explicit refresh, never an implicit permission request during render.
  // A round trip away from the same conversation also discards its old result.
  createEffect(() => { current(); invalidate() })
  function mount(aside: boolean) {
    return ctx.ui.slot({ append: aside ? 'sidebar.content' : 'session.composer.top', render: (input: { sessionID: string }) => createMemo(() => {
      const id = input.sessionID
      if (!id || current() !== id || (!aside && sidebar() === id)) return null
      if (aside) setSidebar(id)
      const node = createElement('text')
      const [width, setWidth] = createSignal(aside ? 28 : Math.max(1, ctx.renderer.width - 10))
      const measure = () => { if (!node.isDestroyed && node.width > 0) setWidth(Math.floor(node.width)) }
      setProp(node, 'width', '100%')
      setProp(node, 'wrapMode', 'none')
      setProp(node, 'onMouseDown', event => {
        if (!event.button && current() === id) ctx.keymap.dispatch('lux.controls')
      })
      insert(node, () => {
        const saved = checked()
        const pref = preference(id)
        const rows = lines(width(), !aside || pref.compact, saved?.id === id ? saved.state : undefined, pref.seconds)
        setProp(node, 'height', rows.length)
        return rows.join('\n')
      })
      ctx.renderer.root.on('layout-changed', measure)
      onCleanup(() => {
        ctx.renderer.root.off('layout-changed', measure)
        if (aside) setSidebar(old => old === id ? undefined : old)
      })
      return node
    }) as unknown as JSX.Element })
  }
  const removeSidebar = mount(true), removeFooter = mount(false)
  return {
    preference, invalidate,
    set(id: string, updates: Partial<{compact: boolean, seconds: number}>) {
      if (current() === id) change(draft => { draft[id] = { ...preference(id), ...updates } })
    },
    async refresh(id: string, read: (signal: AbortSignal) => Promise<Snapshot>) {
      invalidate()
      const controller = active = new AbortController()
      try {
        const state = await read(AbortSignal.any([controller.signal, AbortSignal.timeout(45000)]))
        if (active !== controller || current() !== id) return
        setChecked({ id, state })
        timer = setTimeout(invalidate, 60000)
      } catch {
        if (active === controller && current() === id) ctx.ui.toast.show({ variant: 'warning',
          message: 'Lux refresh unavailable. Check activation and permissions for ping and session_ls.' })
      }
    },
    dispose() { invalidate(); removeSidebar(); removeFooter() },
  }
}
