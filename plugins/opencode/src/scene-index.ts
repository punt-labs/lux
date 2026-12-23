import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Args } from './hub.ts'
import { z } from 'zod'

const listing = z.object({scenes:z.array(z.object({local_id:z.string(), frame_id:z.string(),
  owners:z.array(z.object({connection_id:z.string()}))}))})

// Only authorized calls populate this connection's cache. Reading the sidebar
// never lists shared scenes or inspects a scene's contents.
export class SceneIndex {
  #entries = new Map<string, {title:string, frame:string}>()
  #version = 0
  get version() { return this.#version }
  get titles() { return [...this.#entries.values()].map(s => s.title) }

  apply(name:string, args:Args, result:CallToolResult, key:string, before:number) {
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
        if (!row.owners.some(o => o.connection_id === key)) continue
        next.set(row.local_id, {title:this.#entries.get(row.local_id)?.title ?? row.local_id,
          frame:row.frame_id.replace(`${key}\x1f`, '')})
      }
      this.#entries = next
    } else if (name === 'scene_show' && typeof id === 'string' && text.startsWith('shown:')) {
      const title = typeof args.title === 'string' && args.title.trim() ? args.title : id
      this.#entries.set(id, {title, frame:typeof args.frame_id === 'string' ? args.frame_id : id})
    } else if (name === 'scene_clear' && typeof id === 'string') this.#entries.delete(id)
    else if (name === 'scene_clear_all') this.#entries.clear()
    else if (name === 'frame_end' || name === 'frame_remove') {
      for (const [scene, entry] of this.#entries) if (entry.frame === args.frame_id) this.#entries.delete(scene)
    } else return false
    this.#version++
    return true
  }
}
