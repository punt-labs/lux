/** Keep Lux status visible beside the conversation or above the composer when the sidebar is hidden. */
import { createElement, insert, setProp } from '@opentui/solid'
import type { MouseEvent, TextRenderable } from '@opentui/core'
import type { Context } from '@opencode/plugin/tui/context'
import { createEffect, createMemo, createSignal, onCleanup, type JSX } from 'solid-js'
import { rows } from './controls.ts'
import type { Sidebar } from './rpc.ts'

/**
 * Mount both slots and follow the active conversation. A failed refresh leaves
 * the last good reading in place; switching conversations clears it. The caller
 * forwards change events and disposes the slots when the plugin unloads.
 */
export function panel(
  ctx: Context,
  current: () => string | undefined,
  read: (id: string, signal: AbortSignal) => Promise<Sidebar>,
  switched?: () => void,
) {
  const [sidebar, setSidebar] = createSignal<string>()
  const [saved, save] = createSignal<{ id: string; state: Sidebar }>()
  const [prefs, change] = ctx.storage.memory<Record<string, { compact: boolean; seconds: number }>>(
    'lux.display',
    { initial: {} },
  )
  /** Read this conversation's in-memory layout and manual receive timeout in seconds. */
  const preference = (id: string) => prefs[id] ?? { compact: false, seconds: 0 }
  /** Ignore edits from a dialog whose conversation is no longer active. */
  function set(id: string, updates: Partial<{ compact: boolean; seconds: number }>) {
    if (current() === id) {
      change((draft) => {
        draft[id] = { ...preference(id), ...updates }
      })
    }
  }
  let lookup: AbortController | undefined
  let disposed = false
  /** Supersede any pending read and accept only the latest active conversation's reply. */
  async function changed(id: string) {
    if (disposed || current() !== id) {
      return
    }
    lookup?.abort()
    const controller = (lookup = new AbortController())
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)])
    let state: Sidebar
    try {
      state = await read(id, signal)
    } catch {
      // Keep the last confirmed owner state on a transient read failure.
      if (!controller.signal.aborted) {
        console.warn('Lux sidebar refresh unavailable.')
      }
      return
    }
    if (disposed || lookup !== controller || current() !== id) {
      return
    }
    if (!signal.aborted) {
      save({ id, state })
    }
  }
  const route = createMemo(current)
  createEffect(() => {
    const id = route()
    switched?.()
    lookup?.abort()
    lookup = undefined
    save(undefined)
    if (id) {
      void changed(id)
    }
  })
  function mount(aside: boolean) {
    return ctx.ui.slot({
      append: aside ? 'sidebar.content' : 'session.composer.top',
      render: (input: { sessionID: string }) =>
        createMemo(() => {
          const id = input.sessionID
          if (!id || current() !== id || (!aside && sidebar() === id)) {
            return null
          }
          if (aside) {
            setSidebar(id)
          }
          // The factory returns BaseRenderable for every tag. The text tag has layout coordinates.
          const node = createElement('text') as TextRenderable
          const [width, setWidth] = createSignal(aside ? 28 : Math.max(1, ctx.renderer.width - 10))
          const measure = () => {
            if (!node.isDestroyed && node.width > 0) {
              setWidth(Math.floor(node.width))
            }
          }
          const content = createMemo(() => {
            const value = saved()
            return rows(
              width(),
              !aside || preference(id).compact || width() < 16,
              value?.id === id ? value.state : undefined,
              aside,
            )
          })
          setProp(node, 'width', '100%')
          setProp(node, 'wrapMode', 'none')
          setProp(node, 'onMouseDown', (event: MouseEvent) => {
            if (event.button !== 0 || current() !== id) {
              return
            }
            const action = content()[event.y - node.y]?.action
            if (action === 'toggle') {
              set(id, { compact: !preference(id).compact })
            } else if (action) {
              ctx.keymap.dispatch(`lux.${action}`)
            }
          })
          insert(node, () => {
            const lines = content()
            setProp(node, 'height', lines.length)
            return lines
              .flatMap((line, i) => (i ? [{ text: '\n' }, ...line.parts] : line.parts))
              .map(({ text, tone, bold }) => {
                const span = createElement('span')
                const fg = !tone
                  ? ctx.theme.text.base
                  : tone === 'muted'
                    ? ctx.theme.text.muted
                    : ctx.theme.text.feedback[tone].base
                setProp(span, 'style', { fg, bold: !!bold }, {})
                insert(span, () => text)
                return span
              })
          })
          ctx.renderer.root.on('layout-changed', measure)
          onCleanup(() => {
            ctx.renderer.root.off('layout-changed', measure)
            if (aside) {
              setSidebar((old) => (old === id ? undefined : old))
            }
          })
          return node
        }) as unknown as JSX.Element,
    })
  }
  const removeSidebar = mount(true)
  const removeFooter = mount(false)
  return {
    preference,
    set,
    changed,
    waking: () => (saved()?.state.wake ? saved()?.id : undefined),
    /** Cancel the outstanding read and remove both terminal slots. */
    dispose() {
      disposed = true
      lookup?.abort()
      removeSidebar()
      removeFooter()
    },
  }
}
