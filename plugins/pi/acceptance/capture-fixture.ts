import { mkdir, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { Type } from 'typebox'
import { Value } from 'typebox/value'

/** Test process only: stand in for the absent Display, never capture an operator's screen. */
const request = Type.Object({
  method: Type.Literal('tools/call'),
  id: Type.Number(),
  params: Type.Object({ name: Type.Literal('display_screenshot') }),
})
export default function fixture(): void {
  const send = globalThis.fetch
  let sequence = 0
  const pixel =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg=='

  globalThis.fetch = async (input: Parameters<typeof fetch>[0], init?: RequestInit): Promise<Response> => {
    if (String(input).startsWith(`${process.env.LUX_PI_URL}?`) && typeof init?.body === 'string') {
      const body: unknown = JSON.parse(init.body)
      if (Value.Check(request, body)) {
        const folder = join(homedir(), 'screenshots')
        await mkdir(folder, { recursive: true, mode: 0o700 })
        const path = join(folder, `lux-screenshot-${String(++sequence).padStart(8, '0')}.png`)
        await writeFile(path, Buffer.from(pixel, 'base64'), { mode: 0o600, flag: 'wx' })
        return Response.json({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [{ type: 'text', text: path }] },
        })
      }
    }
    return send(input, init)
  }
}
