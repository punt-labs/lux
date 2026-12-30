import { randomUUID } from 'node:crypto'
import { closeSync, openSync, unlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Type } from 'typebox'
import { preview, PreviewTooLarge } from '../opencode/src/preview.ts'
import type { Owner } from './session.ts'

type CaptureContext = { model?: { input: readonly string[] } }
type Image = {
  content: [{ type: 'image'; mimeType: 'image/png'; data: string }]
  details: Record<string, never>
}

/** Return the whole Display as an image tool result, including in headless Pi. */
export function screenshot(current: () => Owner | undefined): {
  name: string
  label: string
  description: string
  executionMode: 'sequential'
  parameters: ReturnType<typeof Type.Object>
  execute(
    id: string,
    args: unknown,
    signal: AbortSignal | undefined,
    update: unknown,
    ctx: CaptureContext,
  ): Promise<Image>
} {
  return {
    name: 'lux_display_screenshot',
    label: 'Lux Display screenshot',
    description:
      'Capture the entire visible Lux Display, including other sessions’ frames, and return the PNG to the model. Prefer lux_scene_inspect for one scene.',
    executionMode: 'sequential' as const,
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(
      _id: string,
      _args: unknown,
      signal: AbortSignal | undefined,
      _update: unknown,
      ctx: CaptureContext,
    ): Promise<Image> {
      if (!ctx.model?.input.includes('image')) throw Error('Lux capture needs an image-capable model.')
      const data = await verifiedCapture(current, signal, false)
      return {
        content: [{ type: 'image', mimeType: 'image/png', data }],
        details: {},
      }
    },
  }
}

/** Only the explicit local command writes a file. Never interpret a path from the Hub. */
export function saveCapture(current: () => Owner | undefined): Promise<string> {
  return verifiedCapture(current, undefined, true)
}

async function verifiedCapture(
  current: () => Owner | undefined,
  signal: AbortSignal | undefined,
  save: boolean,
): Promise<string> {
  const owner = current()
  if (!owner) throw Error('Use /lux:connect before capturing the Display.')
  const cancel = signal ? AbortSignal.any([owner.lost, signal]) : owner.lost
  cancel.throwIfAborted()
  await owner.authorize()
  cancel.throwIfAborted()
  const result = await owner.hub.call('display_screenshot', {}, cancel)
  cancel.throwIfAborted()
  if (result.isError) throw Error('Lux capture failed. Check the Display before retrying.')
  const [picture, summary] = result.content
  if (
    result.content.length !== 2 ||
    picture?.type !== 'image' ||
    picture.mimeType !== 'image/png' ||
    summary?.type !== 'text'
  )
    throw Error('Invalid Lux capture reply. Check the Hub version.')
  const { data } = picture
  try {
    await preview(data)
    if (Buffer.from(data, 'base64').toString('base64') !== data) throw Error('Invalid base64')
  } catch (error) {
    cancel.throwIfAborted()
    if (error instanceof PreviewTooLarge)
      throw Error('Lux capture exceeds 64 MiB. Resize the Display or use lux_scene_inspect.')
    throw Error('Invalid Lux capture. No image was shared.')
  }
  cancel.throwIfAborted()
  if (owner !== current()) throw Error('Lux session changed; screenshot discarded.')
  await owner.authorize()
  cancel.throwIfAborted()
  if (owner !== current()) throw Error('Lux session changed; screenshot discarded.')
  if (!save) return data
  const path = join(tmpdir(), `lux-screenshot-${randomUUID()}.png`)
  const fd = openSync(path, 'wx', 0o600)
  try {
    try {
      writeFileSync(fd, data, 'base64')
    } finally {
      closeSync(fd)
    }
  } catch (error) {
    unlinkSync(path)
    throw error
  }
  return path
}
