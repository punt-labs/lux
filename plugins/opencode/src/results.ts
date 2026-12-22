import type { CallToolResult } from '@modelcontextprotocol/sdk/types.js'
import { stripVTControlCharacters } from 'node:util'

export interface FormattedResult {
  text: string
  error: boolean
  summary: string
  history: string
  preview?: string
}

// Only fixed operation names and known outcomes may enter synthetic history.
const operations = new Set(`ping status enablement scene_show scene_update scene_table scene_clear scene_clear_all
  scene_ls scene_inspect display_info display_screenshot topic_publish topic_recv topic_subscribe topic_unsubscribe
  session_ls session_identify frame_ls frame_end frame_remove menu_ls menu_set event_ls error_ls show_outcome
  callback_pending callback_register`.split(/\s+/))

function confirmation(name: string, text: string) {
  if (/^scene_(show|table|update)$/.test(name) && text.startsWith('shown:')) return 'Hub accepted the scene.'
  if (/^scene_clear(_all)?$/.test(name) && text === 'cleared') return 'Scene cleared.'
  if (name === 'topic_subscribe' && text.startsWith('subscribed:')) return 'Subscribed.'
  if (name === 'topic_unsubscribe' && text.startsWith('unsubscribed:')) return 'Unsubscribed.'
  if (name === 'topic_publish' && /^delivered:\d{1,10}$/.test(text)) return text
  if (name === 'topic_recv' && text === 'none') return 'No events.'
  if (name === 'ping' && /^pong rtt=\d{1,6}\.\d{3}s$/.test(text)) return text
}

function clean(value: string) {
  return stripVTControlCharacters(value).replace(/\r\n/g, '\n').replace(/[^\S\n ]/gu, ' ')
    .replace(/[\p{Cc}\p{Bidi_Control}]/gu, c => c === '\n' ? c : '').trim()
}

function details(result: CallToolResult) {
  const raw = clean(result.content.map(block => block?.type === 'text' && typeof block.text === 'string'
    ? block.text : '').join('\n'))
  let data = result.structuredContent
  // FastMCP wraps scalar results in {result: ...}; structured tools return objects directly.
  if (data && Object.keys(data).length === 1 && typeof data.result === 'string') data = undefined
  if (!data && /^[{[]/.test(raw) && !result.isError) data = JSON.parse(raw)
  if (data?.kind === 'error') return { error: true, text: clean(String(data.reason ?? raw)) }
  if (result.isError || /^(error:|timeout$|not running$)/i.test(raw)) return { error: true, text: raw }
  return { error: false, text: data ? clean(JSON.stringify(data, null, 2)) : raw }
}

export async function formatResult(name: string, result: CallToolResult): Promise<FormattedResult> {
  const label = operations.has(name) ? name.replaceAll('_', ' ') : 'Lux request'
  const failure = (text: string): FormattedResult => ({ text, error: true,
    summary: `${label} failed`, history: `${label} failed` })
  let detail
  try { detail = details(result) }
  catch { return failure('Malformed Lux response.') }
  const { text, error } = detail
  if (name === 'display_screenshot') return failure('Screenshot preview unavailable.')
  if (!text) return failure('No readable result from Lux.')
  if (error) return failure(text)
  const brief = confirmation(name, text)
  const state = /^(?:Lux repo )?integration: (enabled|off)\b/.exec(text)?.[1]
  const status = (name === 'status' || name === 'enablement') && state ? `integration: ${state}` : undefined
  const summary = brief ?? status ?? `${label} completed`
  return { text: brief ?? text, error: false, summary, history: `${label}: ${brief ?? status ?? 'completed'}` }
}
