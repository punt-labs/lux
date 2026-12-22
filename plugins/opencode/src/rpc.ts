import { Rpc } from '@opencode/plugin/rpc'
import { z } from 'zod'

const action = z.union([
  z.strictObject({ verb: z.enum(['status', 'ping']) }),
  z.strictObject({ verb: z.enum(['enable', 'disable']), scope: z.enum(['local', 'project']) }),
])

export function command(name: string, input = ''): z.infer<typeof action> {
  const words = input.trim().split(/\s+/).filter(Boolean)
  const verb = name === 'lux' ? words.shift() ?? 'status' : name.replace(/^lux\//, '')
  if ((verb === 'status' || verb === 'ping') && !words.length) return { verb }
  if ((verb === 'enable' || verb === 'disable') && words.length < 2) {
    return action.parse({ verb, scope: words[0] ?? 'local' })
  }
  throw Error('Expected status, ping, enable or disable')
}

export const Lux = Rpc.define({ id: 'lux', events: {}, methods: {
  run: {
    input: z.strictObject({ sessionID: z.string().regex(/^ses_[\w-]{1,124}$/), action }),
    output: z.strictObject({ text: z.string(), error: z.boolean() }),
  },
} })
