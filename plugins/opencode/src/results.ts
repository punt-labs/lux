/** Separate terminal details from the limited Lux outcomes recorded in OpenCode history and activity. */
import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import type { Plugin } from '@opencode/plugin'
import { stripVTControlCharacters } from 'node:util'
import { preview, PreviewTooLarge, remoteCapture } from './preview.ts'
import { catalog } from './commands.generated.ts'

/**
 * `text` and the optional local preview path are for the terminal. Only
 * `summary` and `history` belong in the synthetic conversation record.
 */
export interface FormattedResult {
  text: string
  error: boolean
  summary: string
  history: string
  preview?: string
}

// Only fixed operation names and known outcomes may enter synthetic history.
const operations = new Set<string>([
  ...Object.values(catalog).map((entry) => entry.tool),
  'scene_table',
  'show_outcome',
])

function confirmation(name: string, text: string) {
  if (/^scene_(show|table|update)$/.test(name) && text.startsWith('shown:')) {
    return 'Hub accepted the scene.'
  }
  if (/^scene_clear(_all)?$/.test(name) && text === 'cleared') {
    return 'Scene cleared.'
  }
  if (name === 'topic_subscribe' && text.startsWith('subscribed:')) {
    return 'Subscribed.'
  }
  if (name === 'topic_unsubscribe' && text.startsWith('unsubscribed:')) {
    return 'Unsubscribed.'
  }
  if (name === 'topic_publish' && /^delivered:\d{1,10}$/.test(text)) {
    return text
  }
  if (name === 'topic_recv' && text === 'none') {
    return 'No events.'
  }
  if (name === 'ping' && /^pong rtt=\d{1,6}\.\d{3}s$/.test(text)) {
    return text
  }
}

function clean(value: string) {
  return stripVTControlCharacters(value)
    .replace(/\r\n/g, '\n')
    .replace(/[^\S\n ]/gu, ' ')
    .replace(/[\p{Cc}\p{Bidi_Control}]/gu, (c) => (c === '\n' ? c : ''))
    .trim()
}

function details(result: CallToolResult) {
  const raw = clean(
    result.content
      .map((block) => (block?.type === 'text' && typeof block.text === 'string' ? block.text : ''))
      .join('\n'),
  )
  let data: unknown = result.structuredContent
  if (data && typeof data === 'object' && 'result' in data && Object.keys(data).length === 1) {
    if (data.result && typeof data.result === 'object' && !Array.isArray(data.result)) {
      data = data.result
    } else if (typeof data.result === 'string') {
      data = undefined
    }
  }
  if (!data && /^[{[]/.test(raw) && !result.isError) {
    data = JSON.parse(raw)
  }
  if (data && typeof data === 'object' && 'kind' in data && data.kind === 'error') {
    return { error: true, text: clean(String('reason' in data ? (data.reason ?? raw) : raw)) }
  }
  if (result.isError || /^(error:|timeout$|not running$)/i.test(raw)) {
    return { error: true, text: raw }
  }
  return { error: false, text: data ? clean(JSON.stringify(data, null, 2)) : raw }
}

/**
 * Normalize structured and text replies, stripping terminal controls. Malformed
 * replies produce a failure result. Remote, missing or oversized captures can
 * still report success without exposing a path for local preview.
 */
export async function formatResult(name: string, result: CallToolResult): Promise<FormattedResult> {
  const label = operations.has(name) ? name.replaceAll('_', ' ') : 'Lux request'
  const failure = (text: string): FormattedResult => ({
    text,
    error: true,
    summary: `${label} failed`,
    history: `${label} failed`,
  })
  let detail
  try {
    detail = details(result)
  } catch {
    return failure('Malformed Lux response.')
  }
  const { text, error } = detail
  if (name === 'display_screenshot') {
    if (error) {
      // The Hub refused the Display and named the fix. Its text can hold words tested below.
      if (/`lux [a-z]+ restart`/.test(text)) {
        return failure(text)
      }
      if (/already waiting|busy/i.test(text)) {
        return failure('Display busy: a capture is already waiting for a frame.')
      }
      if (/timeout|timed out/i.test(text)) {
        return failure('Capture timed out. The PNG may still arrive. Check before retrying.')
      }
      if (/not running/i.test(text)) {
        return failure('The Display is not running.')
      }
      return failure('Screenshot failed. Check the Display and its screenshot directory.')
    }
    const block = result.content[0]
    if (result.content.length !== 1 || block?.type !== 'text' || block.text !== text) {
      return failure('Invalid capture reply.')
    }
    const unavailable = 'Captured the next painted frame. Local preview unavailable.'
    if (remoteCapture(text)) {
      return { text: unavailable, error: false, summary: unavailable, history: unavailable }
    }
    try {
      await preview(text)
    } catch (cause) {
      if (cause instanceof PreviewTooLarge) {
        const message = 'Captured the next painted frame. PNG exceeds the local preview size limit.'
        return { text: message, error: false, summary: message, history: unavailable }
      }
      if ((cause as NodeJS.ErrnoException).code === 'ENOENT') {
        const message = 'Captured the next painted frame. PNG missing on this host.'
        return { text: message, error: false, summary: message, history: unavailable }
      }
      return failure('Cannot preview locally. The PNG may be unsafe or unsupported.')
    }
    const summary = 'Captured the next painted frame.'
    return { text: summary, summary, history: summary, error: false, preview: text }
  }
  if (!text) {
    return failure('No readable result from Lux.')
  }
  if (error) {
    return failure(text)
  }
  const brief = confirmation(name, text)
  const state = /^(?:Lux repo )?integration: (enabled|off)\b/.exec(text)?.[1]
  const status =
    (name === 'status' || name === 'enablement') && state ? `integration: ${state}` : undefined
  const summary = brief ?? status ?? `${label} completed`
  return {
    text: brief ?? text,
    error: false,
    summary,
    history: `${label}: ${brief ?? status ?? 'completed'}`,
  }
}

/** Strip `lux.` or `lux_` from a known tool name. Ignore unrelated or unknown tools. */
export function operation(tool: unknown) {
  if (typeof tool !== 'string' || !/^lux[._]/.test(tool)) {
    return
  }
  const name = tool.slice(4)
  return operations.has(name) ? name : undefined
}

/**
 * Attach activity metadata to completed tools. For Code Mode, report distinct
 * nested Lux operations because the outer result cannot establish their outcomes.
 */
export function registerActivity(ctx: Plugin.Context) {
  return ctx.tool.hook('execute.after', (event) => {
    if (event.status !== 'completed') {
      return
    }
    const { metadata, content } = event.result
    const name = operation(event.tool)
    const calls: unknown = metadata?.toolCalls
    const nested =
      event.tool === 'execute' && Array.isArray(calls)
        ? [
            ...new Set(
              calls
                .map((call: unknown) =>
                  call && typeof call === 'object' && 'tool' in call
                    ? operation(call.tool)
                    : undefined,
                )
                .filter(Boolean),
            ),
          ]
        : []
    if (!name && !nested.length) {
      return
    }
    const text =
      typeof content === 'string'
        ? content
        : (content?.find((block) => block.type === 'text')?.text ?? '')
    const accepted = name && /^scene_(table|show|update)$/.test(name) && text.startsWith('shown:')
    const output: unknown = event.result.output
    const failed =
      /^(error:|timeout$|not running$)/i.test(text) ||
      !!(output && typeof output === 'object' && 'kind' in output && output.kind === 'error')
    const luxActivity = name
      ? { name, accepted, failed }
      : { name: nested[0], nested: true, count: nested.length }
    event.result = { ...event.result, metadata: { ...metadata, luxActivity } }
  })
}

/** Build a toast from recognized activity fields, ignoring metadata with an unknown operation. */
export function activityMessage(value: unknown) {
  if (
    !value ||
    typeof value !== 'object' ||
    !('name' in value) ||
    typeof value.name !== 'string' ||
    !operations.has(value.name)
  ) {
    return
  }
  const label = value.name.replaceAll('_', ' ')
  if ('nested' in value && value.nested) {
    const more =
      'count' in value && typeof value.count === 'number' && value.count > 1
        ? ` + ${value.count - 1} more`
        : ''
    return { message: `Code Mode called ${label}${more}`, error: false }
  }
  if ('failed' in value && value.failed) {
    return { message: `${label} failed. See tool details.`, error: true }
  }
  const message =
    'accepted' in value && value.accepted ? 'Hub accepted the scene.' : `${label} completed`
  return { message, error: false }
}
