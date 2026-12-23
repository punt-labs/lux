import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args } from './hub.ts'
import { z } from 'zod'

const listing = z.object({scenes:z.array(z.object({local_id:z.string(), frame_id:z.string(),
  status:z.string().default('live'), owners:z.array(z.object({connection_id:z.string()}))}))})

// Only authorized calls populate this connection's cache. Reading the sidebar
// never lists shared scenes or inspects a scene's contents.
export class SceneIndex {
  #entries = new Map<string, {title:string, frame:string}>()
  #expiry = new Map<string, ReturnType<typeof setTimeout>>()
  #version = 0
  get version() { return this.#version }
  get titles() { return [...this.#entries.values()].map(s => s.title) }

  close() {
    for (const timer of this.#expiry.values()) clearTimeout(timer)
    this.#expiry.clear()
    this.#entries.clear()
  }

  #remove(frame:string) {
    for (const [id, entry] of this.#entries) if (entry.frame === frame) this.#entries.delete(id)
  }

  #arm(frame:string, seconds:unknown, changed:()=>void) {
    clearTimeout(this.#expiry.get(frame))
    this.#expiry.delete(frame)
    if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) return
    const schedule = (ms:number) => {
      const chunk = Math.min(ms, 2147483647)
      const timer = setTimeout(() => {
        if (this.#expiry.get(frame) !== timer) return
        if (ms > chunk) return schedule(ms - chunk)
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

  apply(name:string, args:Args, result:CallToolResult, key:string, before:number, changed:()=>void = () => {}) {
    if (result.isError) return false
    const text = result.content[0]?.type === 'text' ? result.content[0].text : ''
    const id = args.scene_id
    if (name === 'scene_ls' && before === this.#version) {
      let raw = result.structuredContent
      if (!raw) { try { raw = JSON.parse(text) } catch { return false } }
      const data = listing.safeParse(raw?.result ?? raw)
      if (!data.success) return false
      const next = new Map<string, {title:string, frame:string}>()
      for (const row of data.data.scenes) {
        if (row.status !== 'live' || !row.owners.some(o => o.connection_id === key)) continue
        next.set(row.local_id, {title:this.#entries.get(row.local_id)?.title ?? row.local_id,
          frame:row.frame_id.replace(`${key}\x1f`, '')})
      }
      this.#entries = next
    } else if ((name === 'scene_show' || name === 'scene_table') && typeof id === 'string' && text.startsWith('shown:')) {
      const title = typeof args.title === 'string' && args.title.trim() ? args.title : id
      const options = name === 'scene_table' ? z.object({frame_id:z.string().nullish(),ttl_seconds:z.number().nullish()}).safeParse(args.frame).data : undefined
      const frame = options?.frame_id ?? (typeof args.frame_id === 'string' ? args.frame_id : id)
      this.#entries.set(id, {title, frame})
      this.#arm(frame, options?.ttl_seconds ?? args.frame_ttl_seconds, changed)
    } else if (name === 'scene_clear' && typeof id === 'string') this.#entries.delete(id)
    else if (name === 'scene_clear_all') this.close()
    else if ((name === 'frame_end' || name === 'frame_remove') && typeof args.frame_id === 'string') {
      let data = result.structuredContent
      if (!data && text.startsWith('{')) { try { data = JSON.parse(text) } catch { return false } }
      if (z.object({kind:z.literal('error')}).safeParse(data?.result ?? data).success) return false
      if (name === 'frame_end' && !z.object({outcome:z.literal('removed')}).safeParse(data?.result ?? data).success) return false
      this.#remove(args.frame_id)
    } else return false
    if (this.#expiry.size) {
      const frames = new Set([...this.#entries.values()].map(entry => entry.frame))
      for (const [frame, timer] of this.#expiry) if (!frames.has(frame)) {
        clearTimeout(timer)
        this.#expiry.delete(frame)
      }
    }
    this.#version++
    return true
  }
}
