/** Keep sidebar reads local. New Hubs order shows and removals on the same socket. */
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args } from './hub.ts'
import { z } from 'zod'
import { payload } from './payload.ts'

const change = z.discriminatedUnion('kind', [
  z.strictObject({ kind: z.literal('scene'), scene_id: z.string().min(1), title: z.string() }),
  z.strictObject({ kind: z.literal('scene_removed'), scene_id: z.string().min(1) }),
])

const listing = z.object({
  scenes: z.array(
    z.object({
      local_id: z.string(),
      frame_id: z.string(),
      status: z.string().default('live'),
      owners: z.array(z.object({ connection_id: z.string() })),
    }),
  ),
})

/** Cache scenes for one connection and expire all titles in a frame together. */
export class SceneIndex {
  #entries = new Map<string, { title: string; frame: string }>()
  #expiry = new Map<string, ReturnType<typeof setTimeout>>()
  #version = 0
  /** Capture before dispatch so a late listing cannot overwrite newer replies or timer expirations. */
  get version() {
    return this.#version
  }
  /** Copy titles in cache order, using local scene IDs for unnamed scenes. */
  get titles() {
    return [...this.#entries.values()].map((s) => s.title)
  }

  /** Local panel facts never expose a scene ID, even as an unnamed scene's fallback. */
  get panelTitles() {
    return [...this.#entries].map(([id, entry]) => {
      const title = entry.title === id ? '' : entry.title
      return title.replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, ' ').trim() || 'Untitled'
    })
  }

  #changed?: () => void
  /** Subscribe before dispatch and detach when the owning session retires. */
  onChange(changed: () => void, signal?: AbortSignal) {
    this.#changed = changed
    signal?.addEventListener(
      'abort',
      () => {
        this.#changed = undefined
      },
      { once: true },
    )
  }

  /** Advance even on a duplicate so a late roster cannot resurrect a removed scene. */
  accept(raw: unknown) {
    const notice = change.parse(raw)
    const id = notice.scene_id
    this.#version++
    if (notice.kind === 'scene_removed') {
      if (!this.#entries.delete(id)) {
        return
      }
    } else {
      const title = notice.title.trim() ? notice.title : id
      if (this.#entries.get(id)?.title === title) {
        return
      }
      // The Hub handles frame expiry on this protocol. Only legacy replies need timers.
      this.#entries.set(id, { title, frame: id })
    }
    this.#changed?.()
  }

  /** Cancel frame timers and discard all cached scenes. */
  close() {
    for (const timer of this.#expiry.values()) {
      clearTimeout(timer)
    }
    this.#expiry.clear()
    this.#entries.clear()
  }

  #remove(frame: string) {
    for (const [id, entry] of this.#entries) {
      if (entry.frame === frame) {
        this.#entries.delete(id)
      }
    }
  }

  #arm(frame: string, seconds: unknown, changed: () => void) {
    clearTimeout(this.#expiry.get(frame))
    this.#expiry.delete(frame)
    if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) {
      return
    }
    const schedule = (ms: number) => {
      const chunk = Math.min(ms, 2147483647)
      const timer = setTimeout(() => {
        if (this.#expiry.get(frame) !== timer) {
          return
        }
        if (ms > chunk) {
          return schedule(ms - chunk)
        }
        this.#expiry.delete(frame)
        this.#remove(frame)
        this.#version++
        changed()
      }, chunk)
      timer.unref()
      this.#expiry.set(frame, timer)
    }
    schedule(seconds * 1000)
  }

  /**
   * Return true when the caller should refresh the sidebar. Accept a listing
   * only at its original version and keep only live scenes owned by `key`.
   * The callback reports later frame expiration, independent of this reply.
   */
  apply(
    name: string,
    args: Args,
    result: CallToolResult,
    key: string,
    before: number,
    changed: () => void = () => {},
  ) {
    if (result.isError) {
      return false
    }
    const text = result.content[0]?.type === 'text' ? result.content[0].text : ''
    const id = args.scene_id
    if (name === 'scene_ls' && before === this.#version) {
      let raw: unknown
      try {
        raw = payload(result)
      } catch {
        return false
      }
      const data = listing.safeParse(raw)
      if (!data.success) {
        return false
      }
      const next = new Map<string, { title: string; frame: string }>()
      for (const row of data.data.scenes) {
        if (row.status !== 'live' || !row.owners.some((o) => o.connection_id === key)) {
          continue
        }
        next.set(row.local_id, {
          title: this.#entries.get(row.local_id)?.title ?? row.local_id,
          frame: row.frame_id.replace(`${key}\x1f`, ''),
        })
      }
      this.#entries = next
    } else if (
      (name === 'scene_show' || name === 'scene_table') &&
      typeof id === 'string' &&
      text.startsWith('shown:')
    ) {
      const title = typeof args.title === 'string' && args.title.trim() ? args.title : id
      const options =
        name === 'scene_table'
          ? z
              .object({ frame_id: z.string().nullish(), ttl_seconds: z.number().nullish() })
              .safeParse(args.frame).data
          : undefined
      const frame = options?.frame_id ?? (typeof args.frame_id === 'string' ? args.frame_id : id)
      this.#entries.set(id, { title, frame })
      this.#arm(frame, options?.ttl_seconds ?? args.frame_ttl_seconds, changed)
    } else if (name === 'scene_clear' && typeof id === 'string') {
      this.#entries.delete(id)
    } else if (name === 'scene_clear_all') {
      this.close()
    } else if (
      (name === 'frame_end' || name === 'frame_remove') &&
      typeof args.frame_id === 'string'
    ) {
      let data: unknown
      try {
        data = payload(result)
      } catch {
        return false
      }
      if (z.object({ kind: z.literal('error') }).safeParse(data).success) {
        return false
      }
      if (
        name === 'frame_end' &&
        !z.object({ outcome: z.literal('removed') }).safeParse(data).success
      ) {
        return false
      }
      this.#remove(args.frame_id)
    } else {
      return false
    }
    if (this.#expiry.size) {
      const frames = new Set([...this.#entries.values()].map((entry) => entry.frame))
      for (const [frame, timer] of this.#expiry) {
        if (!frames.has(frame)) {
          clearTimeout(timer)
          this.#expiry.delete(frame)
        }
      }
    }
    this.#version++
    return true
  }
}
