import { z } from 'zod'

// Both installation probes must exercise the package npm actually packed.
const archive = z.object({
  name: z.literal('@punt-labs/lux-opencode'),
  filename: z.string().regex(/^[^/\\]+\.tgz$/),
  version: z.string(),
})

/** @param {string} output JSON from npm pack */
export function packed(output) {
  return z.tuple([archive]).parse(JSON.parse(output))[0]
}

// An anonymous connection can appear alongside the identified probe sessions.
const owner = z.object({
  connection_id: z.string(),
  identity: z.object({ repo: z.string().nullish(), agent: z.string().nullish() }).nullish(),
})
export const roster = z.object({
  clients: z.array(owner.extend({ subscribed_topics: z.array(z.string()) })),
})
export const listing = z.object({
  frames: z.array(z.object({ title: z.string(), scene_ids: z.array(z.string()) })),
  scenes: z.array(z.object({ scene_id: z.string(), local_id: z.string(), owners: z.array(owner) })),
})
