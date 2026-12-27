import type { ExtensionContext } from '@earendil-works/pi-coding-agent'
import { Type } from 'typebox'
import { capture, existingCaptures, PreviewTooLarge } from '../opencode/src/preview.ts'
import type { Owner } from './session.ts'

type Consent = Pick<ExtensionContext, 'hasUI'> & {
  ui: Pick<ExtensionContext['ui'], 'confirm'>
  model?: { input: readonly string[] }
}
type Image = {
  content: [{ type: 'image'; mimeType: 'image/png'; data: string }]
  details: Record<string, never>
}

/** Only an interactive, per-call decision may disclose the entire shared Display. */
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
    ctx: Consent,
  ): Promise<Image>
} {
  return {
    name: 'lux_display_screenshot',
    label: 'Lux Display screenshot',
    description:
      'Ask the user to share the entire Lux Display with the current model. Prefer lux_scene_inspect for a single owned scene.',
    executionMode: 'sequential' as const,
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(
      _id: string,
      _args: unknown,
      signal: AbortSignal | undefined,
      _update: unknown,
      ctx: Consent,
    ): Promise<Image> {
      const owner = current()
      if (!owner) throw Error('Use /lux connect before capturing the Display.')
      if (!ctx.hasUI || !ctx.model?.input.includes('image'))
        throw Error('Lux capture needs an interactive session and an image-capable model.')
      const cancel = signal ? AbortSignal.any([owner.lost, signal]) : owner.lost
      cancel.throwIfAborted()
      if (
        !(await ctx.ui.confirm(
          'Capture the entire Lux Display?',
          'Save all visible frames, including other sessions, to a local PNG. You can review the file before sharing.',
          { signal: cancel },
        ))
      )
        throw Error('Lux capture declined.')
      cancel.throwIfAborted()
      await owner.authorize()
      cancel.throwIfAborted()
      const existing = await existingCaptures()
      cancel.throwIfAborted()
      const result = await owner.hub.call('display_screenshot', {}, cancel)
      const block = result.content[0]
      if (result.isError || result.content.length !== 1 || block?.type !== 'text')
        throw Error('Lux capture failed. Check the Display before retrying.')
      cancel.throwIfAborted()
      const read = (): Promise<Buffer> =>
        capture(block.text, existing).catch((error: unknown): never => {
          cancel.throwIfAborted()
          if (error instanceof PreviewTooLarge)
            throw Error('Lux capture exceeds 64 MiB. Resize the Display or use lux_scene_inspect.')
          throw Error('Invalid Lux capture. No image was shared.')
        })
      const bytes = await read()
      cancel.throwIfAborted()
      if (owner !== current()) throw Error('Lux session changed; screenshot discarded.')
      if (
        !(await ctx.ui.confirm(
          'Send this PNG to the model?',
          `Review ${block.text} before approving. All visible frames may be stored in conversation history.`,
          { signal: cancel },
        ))
      )
        throw Error('Lux sharing declined.')
      cancel.throwIfAborted()
      await owner.authorize()
      const reviewed = await read()
      cancel.throwIfAborted()
      if (owner !== current() || !bytes.equals(reviewed)) throw Error('Capture changed. No image was shared.')
      return {
        content: [{ type: 'image', mimeType: 'image/png', data: bytes.toString('base64') }],
        details: {},
      }
    },
  }
}
