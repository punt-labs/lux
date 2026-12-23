import assert from 'node:assert/strict'
import { z } from 'zod'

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
