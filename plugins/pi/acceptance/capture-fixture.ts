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
  const pixel =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg=='

  globalThis.fetch = async (input: Parameters<typeof fetch>[0], init?: RequestInit): Promise<Response> => {
    if (String(input).startsWith(`${process.env.LUX_PI_URL}?`) && typeof init?.body === 'string') {
      const body: unknown = JSON.parse(init.body)
      if (Value.Check(request, body)) {
        return Response.json({
          jsonrpc: '2.0',
          id: body.id,
          result: {
            content: [
              { type: 'image', mimeType: 'image/png', data: pixel },
              { type: 'text', text: 'Captured the next painted frame.' },
            ],
          },
        })
      }
    }
    return send(input, init)
  }
}
