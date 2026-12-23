import { Rpc } from '@opencode/plugin/rpc'
import { z } from 'zod'
import { catalog } from './commands.generated.ts'
import { parse, type Verb } from './arguments.ts'
import type { Args } from './hub.ts'

export const verbs = Object.keys(catalog).filter((key): key is Verb => key !== 'lux')
const action = z.union([
  z.strictObject({ verb: z.enum(verbs), input: z.string().max(1_048_576).optional() }),
  z.strictObject({ verb: z.enum(['enable', 'disable']), scope: z.enum(['local', 'project']) }),
])

export type Action = z.infer<typeof action>

export function operation(request: Action): { name: string, args: Args } {
  if ('scope' in request) return { name: 'enablement', args: { action: request.verb, scope: request.scope } }
  return { name: catalog[request.verb].tool, args: parse(request.verb, request.input ?? '') }
}

export function command(name: string, input = ''): Action {
  if (name !== 'lux' && !name.startsWith('lux/')) throw Error('Unknown Lux command')
  const words = input.trim().split(/\s+/).filter(Boolean)
  const verb = name === 'lux' ? words.shift() ?? 'status' : name.slice(4)
  if (name === 'lux' && (verb === 'status' || verb === 'ping') && !words.length) return { verb }
  if ((verb === 'enable' || verb === 'disable') && words.length < 2) {
    return action.parse({ verb, scope: words[0] ?? 'local' })
  }
  if (name === 'lux' || verb === 'lux' || !Object.hasOwn(catalog, verb)) throw Error('Expected /lux [status|enable|disable]')
  const request = action.parse({ verb, ...(input.trim() && { input: input.trim() }) })
  operation(request)
  return request
}

const sessionID = z.string().regex(/^ses_[\w-]{1,124}$/)
export const selection = z.enum(['scene', 'frame', 'topic'])
export type Selection = z.infer<typeof selection>
export const response = z.strictObject({
  text: z.string(), error: z.boolean(), summary: z.string(), history: z.string(),
  preview: z.string().optional(), unsaved: z.boolean().optional(),
})
export type Response = z.infer<typeof response>

const snapshot = z.strictObject({ owner: z.string().regex(/^[a-f0-9]{6}$/),
  display: z.enum(['ready', 'unavailable']), pending: z.int().nonnegative() })
export type Snapshot = z.infer<typeof snapshot>

const sidebar = z.strictObject({status:z.enum(['connected','disconnected','disabled','offline']),
  wake:z.boolean(), scenes:z.array(z.string())})
export type Sidebar = z.infer<typeof sidebar>
export const Lux = Rpc.define({ id: 'lux', events: { inbox: { schema: z.strictObject({ sessionID }) },
  changed: {schema:z.strictObject({sessionID})} }, methods: {
  sidebar: {input:z.strictObject({sessionID}), output:sidebar},
  connect: {input:z.strictObject({sessionID}), output:sidebar},
  wake: { input: z.strictObject({ sessionID, enabled: z.union([z.boolean(), z.literal('toggle')]).optional() }),
    output: z.strictObject({ enabled: z.boolean(), error: z.string().optional() }) },
  pending: { input: z.strictObject({ sessionID }), output: z.strictObject({ pending: z.boolean(), wake: z.boolean() }) },
  snapshot: { input: z.strictObject({ sessionID }), output: snapshot },
  run: {
    input: z.strictObject({ sessionID, action }), output: response,
  },
  choices: {
    input: z.strictObject({ sessionID, kind: selection }),
    output: z.strictObject({ names: z.array(z.string()), error: z.string().optional() }),
  },
} })
