import assert from 'node:assert/strict'
import { z } from 'zod'
import { setTimeout as delay } from 'node:timers/promises'

/**
 * Synchronous demo-stack commands used by the visual probes. Each click must
 * complete before checking the resulting session state.
 * @typedef {(...args: ['click', number, number] | ['click', number, number, '--expect-event'] | ['screenshot', string] | ['key',string]) => void} Demo
 */

const bounds = z.object({ x: z.number(), y: z.number(), width: z.number(), height: z.number() })
const painted = z.record(z.string(), z.object({ rect: bounds }))
const inspection = z.object({
  elements: z.array(
    z.object({
      id: z.string(),
      resolved_props: z.object({ value: z.json().optional() }).optional(),
    }),
  ),
  geometry: z.object({ elements: painted.optional() }).nullish(),
})

/**
 * A scene may be inspectable before its first paint. Absence of geometry
 * allows a retry; malformed coordinates must fail before issuing a click.
 * @param {string} text JSON transcript returned by scene_inspect.
 */
export function inspectScene(text) {
  return inspection.parse(JSON.parse(text))
}

/** A newly shown frame may await the Display's first placement decision.
 * Retry only the read, never the show or a user interaction.
 * @param {import('./control.mjs').Control} client
 * @param {string} scene_id
 */
export async function afterShow(client, scene_id) {
  const signal = AbortSignal.timeout(10000)
  for (;;) {
    const text = await client.call('scene_inspect', { scene_id, want_geometry: true })
    if (!z.object({ code: z.literal('not_found') }).safeParse(JSON.parse(text)).success) {
      return text
    }
    await delay(100, undefined, { signal })
  }
}

/**
 * Require a painted target before computing a click position.
 * @param {z.infer<typeof painted>} elements
 * @param {string} id
 */
export function rectangle(elements, id) {
  const target = elements[id]
  assert.ok(target, `No painted geometry for ${id}`)
  return target.rect
}
