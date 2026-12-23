/** Translate terminal command text into Hub arguments without invoking a shell. */
import { z } from 'zod'
import { catalog } from './commands.generated.ts'
import type { Args } from './hub.ts'

/** Catalog command with its own argument grammar. The root `/lux` has separate routing. */
export type Verb = Exclude<keyof typeof catalog, 'lux'>
const list = z.array(z.record(z.string(), z.unknown()))
const frameOptions = z.strictObject({
  title: z.string().optional(),
  layout: z.enum(['single', 'rows', 'columns', 'grid']).optional(),
  frame_id: z.string().min(1).optional(),
  frame_title: z.string().optional(),
  frame_size: z.tuple([z.number().positive(), z.number().positive()]).optional(),
  frame_flags: z.record(z.string(), z.boolean()).optional(),
  frame_layout: z.enum(['tab', 'stack']).optional(),
  frame_ttl_seconds: z.number().positive().optional(),
  frame_lifetime: z.enum(['owned', 'detached']).optional(),
  frame_end_action: z.enum(['hub_remove', 'owner', 'none']).optional(),
})

// Split only at whitespace outside JSON. Let JSON.parse handle escaped quotes,
// nested values and Unicode. Input is never interpreted as a shell command.
function split(input: string): string[] {
  const tokens: string[] = []
  let depth = 0
  let quoted = false
  let start = 0
  for (let i = 0; i < input.length; i++) {
    const c = input[i]!
    if (quoted && c === '\\') {
      i++
      continue
    }
    if (c === '"') {
      quoted = !quoted
    } else if (!quoted) {
      if (c === '[' || c === '{') {
        depth++
      }
      if (c === ']' || c === '}') {
        depth--
      }
      if (depth < 0) {
        throw Error('Unmatched bracket')
      }
      if (!depth && /\s/u.test(c)) {
        if (i > start) {
          tokens.push(input.slice(start, i))
        }
        start = i + 1
      }
    }
  }
  if (quoted || depth) {
    throw Error('Incomplete JSON')
  }
  if (start < input.length) {
    tokens.push(input.slice(start))
  }
  return tokens
}

function text(token: string | undefined): string {
  if (!token) {
    throw Error('Missing value')
  }
  const value: unknown = token.startsWith('"') ? JSON.parse(token) : token
  if (typeof value !== 'string' || !value.trim() || /\p{Cc}/u.test(value)) {
    throw Error('Invalid text')
  }
  return value
}

function options(tokens: string[]): Args {
  const args: Args = {}
  for (const token of tokens) {
    const index = token.indexOf('=')
    const key = token.slice(0, index)
    if (index <= 0 || !/^[a-z][a-z_]*$/.test(key) || Object.hasOwn(args, key)) {
      throw Error('Invalid option')
    }
    const raw = token.slice(index + 1)
    args[key] = [
      'frame_flags',
      'frame_size',
      'frame_ttl_seconds',
      'want_visibility',
      'want_geometry',
    ].includes(key)
      ? JSON.parse(raw)
      : text(raw)
  }
  return args
}

/** Show the accepted slash syntax, including limits specific to OpenCode. */
export function usage(verb: Verb): string {
  if (verb === 'scene-ls') {
    return '/lux/scene-ls [want_visibility=true]'
  }
  const hint =
    verb === 'topic-recv'
      ? '[timeout_seconds=0..60]'
      : verb === 'status'
        ? '[repo]'
        : catalog[verb].hint
  return `/lux/${verb} ${hint}`.trim()
}

/**
 * Validate positional values, JSON containers and options for one command.
 * The Hub validates individual elements and patches. On failure, throw usage
 * alone so a malformed argument cannot leak a form or payload into diagnostics.
 */
export function parse(verb: Verb, input: string): Args {
  try {
    const tokens = split(input.trim())
    const [first, second, ...rest] = tokens
    switch (verb) {
      case 'scene-show':
        return {
          scene_id: text(first),
          elements: list.parse(JSON.parse(second!)),
          ...frameOptions.parse(options(rest)),
        }
      case 'scene-update':
        if (rest.length) {
          throw Error()
        }
        return { scene_id: text(first), patches: list.parse(JSON.parse(second!)) }
      case 'scene-inspect':
        return {
          scene_id: text(first),
          ...z
            .strictObject({ want_geometry: z.boolean().optional() })
            .parse(options(tokens.slice(1))),
        }
      case 'scene-ls':
        return z.strictObject({ want_visibility: z.boolean().optional() }).parse(options(tokens))
      case 'topic-publish':
        if (rest.length) {
          throw Error()
        }
        return {
          topic: text(first),
          ...(second && { payload: z.record(z.string(), z.unknown()).parse(JSON.parse(second)) }),
        }
      case 'callback-register':
        return { callback_id: text(first), label: text(tokens.slice(1).map(text).join(' ')) }
      case 'session-identify':
        return {
          kind: z.enum(['mcp-session', 'cli', 'app']).parse(first),
          name: text(second),
          ...z
            .strictObject({
              agent: z.string().optional(),
              host: z.string().optional(),
              repo: z.string().optional(),
            })
            .parse(options(rest)),
        }
    }
    if (second !== undefined) {
      throw Error()
    }
    switch (verb) {
      case 'status':
        return first ? { repo: text(first) } : {}
      case 'scene-clear':
        return { scene_id: text(first) }
      case 'frame-end':
      case 'frame-remove':
        return { frame_id: text(first) }
      case 'topic-subscribe':
      case 'topic-unsubscribe':
        return { topic: text(first) }
      case 'service-register':
        return { service: text(first) }
      case 'menu-set':
        return { menus: list.parse(JSON.parse(first!)) }
      case 'display-info':
        return first
          ? { part: z.enum(['meta', 'window', 'theme', 'state', 'link', 'mode']).parse(first) }
          : {}
      case 'event-ls':
      case 'error-ls':
        if (!first) {
          return {}
        }
        if (!/^\d+$/.test(first)) {
          throw Error()
        }
        return { count: z.int().nonnegative().parse(Number(first)) }
      case 'topic-recv': {
        if (!first) {
          return {}
        }
        const value = first.replace(/^timeout_seconds=/, '')
        if (!/^\d+(\.\d+)?$/.test(value)) {
          throw Error()
        }
        return { timeout_seconds: z.number().min(0).max(60).parse(Number(value)) }
      }
      case 'ping':
      case 'scene-clear-all':
      case 'display-screenshot':
      case 'frame-ls':
      case 'menu-ls':
      case 'session-ls':
      case 'callback-pending':
      case 'service-ls':
        if (first) {
          throw Error()
        }
        return {}
    }
  } catch {
    throw Error(`Invalid arguments. Usage: ${usage(verb)}`)
  }
}
