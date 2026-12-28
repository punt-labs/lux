import assert from 'node:assert/strict'
import test from 'node:test'
import { crc32, deflateSync } from 'node:zlib'
import { formatResult } from '../src/results.ts'
import { preview } from '../src/preview.ts'
import { present } from '../src/presentation.ts'
import type { Plugin } from '@opencode/plugin/tui'

function chunk(type: string, data: Buffer) {
  const bytes = Buffer.concat([Buffer.alloc(4), Buffer.from(type), data, Buffer.alloc(4)])
  bytes.writeUInt32BE(data.length)
  bytes.writeUInt32BE(crc32(bytes.subarray(4, -4)), bytes.length - 4)
  return bytes
}

function png(width = 2, height = 1) {
  const header = Buffer.from('00000002000000010806000000', 'hex')
  header.writeUInt32BE(width)
  header.writeUInt32BE(height, 4)
  return Buffer.concat([
    Buffer.from('89504e470d0a1a0a', 'hex'),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.from('01000000ffffffff00', 'hex'))),
    chunk('IEND', Buffer.alloc(0)),
  ])
}

test('a thin bright frame on the dark Lux canvas remains visible in a thumbnail', async () => {
  const header = Buffer.from('00000100000000400806000000', 'hex')
  const body = Buffer.alloc(1025 * 64)
  for (let y = 0; y < 64; y++) {
    for (let x = 0; x < 256; x++) {
      body.writeUInt32BE(x === 64 ? 0x00dfffff : 0x232426ff, 1025 * y + 1 + x * 4)
    }
  }
  const data = Buffer.concat([
    Buffer.from('89504e470d0a1a0a', 'hex'),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(body)),
    chunk('IEND', Buffer.alloc(0)),
  ]).toString('base64')
  const row = (await preview(data, 12, 6)).split('\n')[1]!
  assert.notEqual(row[3], row[0])
})

test('every PNG row filter gives the same thumbnail', async () => {
  const width = 16
  const height = 12
  const stride = width * 4
  const pixel = (x: number, y: number) =>
    x < 0 || y < 0 ? 0 : (x * 37 + y * 91 + ((x * y) % 23) * 11) % 256
  const predict = [
    () => 0,
    (left: number) => left,
    (_left: number, up: number) => up,
    (left: number, up: number) => Math.floor((left + up) / 2),
    (left: number, up: number, diagonal: number) => {
      const estimate = left + up - diagonal
      return [left, up, diagonal].reduce((best, value) =>
        Math.abs(estimate - value) < Math.abs(estimate - best) ? value : best,
      )
    },
  ]
  const thumbnails = await Promise.all(
    predict.map((filter, type) => {
      const body = Buffer.alloc((stride + 1) * height)
      for (let y = 0; y < height; y++) {
        body[y * (stride + 1)] = type
        for (let x = 0; x < stride; x++) {
          const guess = filter(pixel(x - 4, y), pixel(x, y - 1), pixel(x - 4, y - 1))
          body[y * (stride + 1) + 1 + x] = pixel(x, y) - guess
        }
      }
      const header = Buffer.from('000000100000000c0806000000', 'hex')
      const data = Buffer.concat([
        Buffer.from('89504e470d0a1a0a', 'hex'),
        chunk('IHDR', header),
        chunk('IDAT', deflateSync(body)),
        chunk('IEND', Buffer.alloc(0)),
      ])
      return preview(data.toString('base64'), 16, 6)
    }),
  )
  assert.ok(new Set(thumbnails[0]!.split('\n').slice(1).join('')).size > 2)
  assert.deepEqual(thumbnails, Array(5).fill(thumbnails[0]))
})

const capture = (data: string) =>
  formatResult('display_screenshot', {
    content: [
      { type: 'image', mimeType: 'image/png', data },
      { type: 'text', text: 'Lux, 2 x 1' },
    ],
  })

test('the returned picture is previewed and stays out of the recorded text', async () => {
  const data = png().toString('base64')
  const formatted = await capture(data)
  const { preview: picture, ...recorded } = formatted
  assert.equal(picture, data)
  assert.equal(recorded.error, false)
  assert.ok(!JSON.stringify(recorded).includes(data))
  const alerts: string[] = []
  const route = { type: 'session', sessionID: 'a' }
  const ctx = {
    renderer: { width: 80, height: 24 },
    ui: {
      router: { current: () => route },
      dialog: { alert: ({ message }: { message: string }) => alerts.push(message) },
    },
  } as unknown as Plugin.Context
  await present(ctx, formatted, 'a')
  assert.deepEqual(alerts, ['2 × 1 PNG\n █'])
  const pending = present(ctx, formatted, 'a')
  route.sessionID = 'b'
  await pending
  assert.equal(alerts.length, 1)
})

test('a picture too large to preview still reports the capture', async () => {
  const large = await capture(png(6016, 3384).toString('base64'))
  assert.equal(large.error, false)
  assert.equal(large.preview, undefined)
  assert.match(large.text, /size limit/)
})

test('damaged picture bytes are refused without quoting them', async () => {
  for (const data of [Buffer.from('private'), png(50000), png().subarray(0, -1)]) {
    const failed = await capture(data.toString('base64'))
    assert.equal(failed.error, true)
    assert.equal(failed.preview, undefined)
    assert.ok(!JSON.stringify(failed).includes(data.toString('base64')))
    await assert.rejects(preview(data.toString('base64'), 80, 24))
  }
})

test('capture diagnostics distinguish busy, late, offline and other failures', async () => {
  for (const [message, reason] of [
    ['a screenshot is already waiting for the next frame', /busy/i],
    ['error: timeout', /took too long/i],
    ['The screenshot took too long. Try again.', /took too long/i],
    ['The Lux Display is not running. Run `lux display start` on its machine.', /not running/i],
    ['not running', /not running/i],
    ['error: cannot write /private', /failed/i],
  ] as const) {
    const result = await formatResult('display_screenshot', {
      content: [{ type: 'text', text: message }],
      isError: true,
    })
    assert.equal(result.error, true)
    assert.match(result.text, reason)
    assert.doesNotMatch(JSON.stringify(result), /private/)
  }
})

test('a capture failure says what to do', async () => {
  const failed = async (content: string) =>
    (
      await formatResult('display_screenshot', {
        content: [{ type: 'text', text: content }],
        isError: true,
      })
    ).text
  assert.equal(
    await failed('not running'),
    'The Lux Display is not running. Run `lux display start` on its machine.',
  )
  assert.equal(await failed('error: timeout'), 'The screenshot took too long. Try again.')
  const old = await formatResult('display_screenshot', {
    content: [{ type: 'text', text: '/private/a.png' }],
  })
  assert.match(old.text, /^Invalid capture reply\..*older version.*`lux hub restart`/)
})
