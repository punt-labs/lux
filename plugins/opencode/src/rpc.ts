/** Define the command grammar and RPC contract shared by the terminal and the OpenCode server. */
import { Rpc } from '@opencode/plugin/rpc'
import { z } from 'zod'
import { catalog } from './commands.generated.ts'
import { parse, type Verb } from './arguments.ts'
import type { Args } from './hub.ts'
import { origin } from './origin.ts'

/** Catalog entries addressable as `/lux/<verb>` in catalog order. */
export const verbs = Object.keys(catalog).filter((key): key is Verb => key !== 'lux')
const action = z.union([
  z.strictObject({ verb: z.enum(verbs), input: z.string().max(1_048_576).optional() }),
  z.strictObject({ verb: z.enum(['enable', 'disable']), scope: z.enum(['local', 'project']) }),
])

/** A scoped activation change or a command whose argument text still needs server validation. */
export type Action = z.infer<typeof action>

/** Resolve an action to a Hub tool and validated arguments. Invalid command text throws before dispatch. */
export function operation(request: Action): { name: string; args: Args } {
  if ('scope' in request) {
    return { name: 'enablement', args: { action: request.verb, scope: request.scope } }
  }
  return { name: catalog[request.verb].tool, args: parse(request.verb, request.input ?? '') }
}

/**
 * Parse a slash name without its leading slash. Bare `/lux` checks status;
 * activation changes default to local scope. Reject unknown names, invalid
 * scopes and malformed arguments before making an RPC.
 */
export function command(name: string, input = ''): Action {
  if (name !== 'lux' && !name.startsWith('lux/')) {
    throw Error('Unknown Lux command')
  }
  const words = input.trim().split(/\s+/).filter(Boolean)
  const verb = name === 'lux' ? (words.shift() ?? 'status') : name.slice(4)
  if (name === 'lux' && (verb === 'status' || verb === 'ping') && !words.length) {
    return { verb }
  }
  if ((verb === 'enable' || verb === 'disable') && words.length < 2) {
    return action.parse({ verb, scope: words[0] ?? 'local' })
  }
  if (name === 'lux' || verb === 'lux' || !Object.hasOwn(catalog, verb)) {
    throw Error('Expected /lux [status|enable|disable]')
  }
  const request = action.parse({ verb, ...(input.trim() && { input: input.trim() }) })
  operation(request)
  return request
}

const sessionID = z.string().regex(/^ses_[\w-]{1,124}$/)
/** Restrict name lookups to the resource kinds supported by the chooser. */
export const selection = z.enum(['scene', 'frame', 'topic'])
/** Resource kind that determines which Hub listing supplies choices. */
export type Selection = z.infer<typeof selection>
/** Validate the terminal reply, including optional preview and history-save status. */
export const response = z.strictObject({
  text: z.string(),
  error: z.boolean(),
  summary: z.string(),
  history: z.string(),
  preview: z.string().optional(),
  unsaved: z.boolean().optional(),
})
/** `unsaved` reports a history failure independently of the operation's `error` flag. */
export type Response = z.infer<typeof response>

const snapshot = z.strictObject({
  owner: z.string().regex(/^[a-f0-9]{6}$/),
  display: z.enum(['ready', 'unavailable']),
  pending: z.int().nonnegative(),
})
/** Explicit refresh result with a shortened owner label and the connection's inbox depth. */
export type Snapshot = z.infer<typeof snapshot>

const sidebar = z.strictObject({
  status: z.enum([
    'connected',
    'disconnected',
    'disabled',
    'offline',
    'reconnecting',
    'permission',
  ]),
  wake: z.boolean(),
  wakeRequested: z.boolean().optional(),
  delivery: z.enum(['saving', 'retrying', 'unavailable', 'paused', 'denied']).optional(),
  scenes: z.array(z.string()),
})
/** Passive view of checkout status, wake consent and cached scene titles for one conversation. */
export type Sidebar = z.infer<typeof sidebar>
/** Session-scoped manager methods. Events identify the conversation whose state needs a fresh read. */
export const Lux = Rpc.define({
  id: 'lux',
  events: {
    inbox: { schema: z.strictObject({ sessionID }) },
    changed: { schema: z.strictObject({ sessionID }) },
  },
  methods: {
    sidebar: {
      input: z.strictObject({
        sessionID,
        origin: origin.optional(),
        selected: z.boolean().optional(),
      }),
      output: sidebar,
    },
    connect: {
      input: z.strictObject({
        sessionID,
        profile: z.uuid().optional(),
        automatic: z.boolean().optional(),
        origin: origin.optional(),
      }),
      output: sidebar,
    },
    disconnect: {
      input: z.strictObject({ sessionID, profile: z.uuid().optional() }),
      output: z.boolean(),
    },
    wake: {
      input: z.strictObject({
        sessionID,
        enabled: z.union([z.boolean(), z.literal('toggle')]).optional(),
      }),
      output: z.strictObject({
        enabled: z.boolean(),
        requested: z.boolean().optional(),
        error: z.string().optional(),
      }),
    },
    pending: {
      input: z.strictObject({ sessionID }),
      output: z.strictObject({ pending: z.boolean(), wake: z.boolean() }),
    },
    snapshot: { input: z.strictObject({ sessionID }), output: snapshot },
    run: {
      input: z.strictObject({ sessionID, action, origin: origin.optional() }),
      output: response,
    },
    choices: {
      input: z.strictObject({ sessionID, kind: selection }),
      output: z.strictObject({ names: z.array(z.string()), error: z.string().optional() }),
    },
  },
})
