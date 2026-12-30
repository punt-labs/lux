import assert from 'node:assert/strict'
import fs from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { saveCapture, screenshot } from './capture.ts'
import type { Owner } from './session.ts'

await test('a failed local save removes partial pixels without removing an existing file', async (t: TestContext): Promise<void> => {
  const root = fs.mkdtempSync(join(tmpdir(), 'lux-save-'))
  const env = process.env.TMPDIR
  const write = fs.writeFileSync
  const existing = join(root, 'existing.png')
  write(existing, 'keep')
  process.env.TMPDIR = root
  const noop = async (): Promise<void> => undefined
  const owner: Owner = {
    lost: new AbortController().signal,
    authorize: noop,
    close: noop,
    topics: { change: noop },
    hub: {
      close: noop,
      call: async () => ({
        content: [
          {
            type: 'image',
            mimeType: 'image/png',
            data: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg==',
          },
          { type: 'text', text: existing },
        ],
      }),
    },
  }
  try {
    t.mock.method(fs, 'writeFileSync', (file: fs.PathOrFileDescriptor): never => {
      write(file, 'partial')
      throw Error('ENOSPC')
    })
    syncBuiltinESMExports()
    await assert.rejects(
      saveCapture((): Owner => owner),
      /ENOSPC/,
    )
    assert.deepEqual(fs.readdirSync(root), ['existing.png'])
    assert.equal(fs.readFileSync(existing, 'utf8'), 'keep')
  } finally {
    t.mock.restoreAll()
    syncBuiltinESMExports()
    if (env === undefined) delete process.env.TMPDIR
    else process.env.TMPDIR = env
    fs.rmSync(root, { recursive: true })
  }
})

await test('screenshot validates only the current Hub image and rechecks ownership before sharing', async (): Promise<void> => {
  const data =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg=='
  const image = { type: 'image' as const, mimeType: 'image/png', data }
  const summary = { type: 'text' as const, text: 'private summary' }
  let reply: Awaited<ReturnType<Owner['hub']['call']>> = { content: [image, summary] }
  let current: Owner | undefined
  const tool = screenshot((): Owner | undefined => current)
  let captures = 0
  let captured = false
  let replace = false
  let revoked = false
  const ctx = {
    hasUI: false,
    model: { input: ['image'] },
    ui: { confirm: async (): Promise<never> => assert.fail('unexpected screenshot prompt') },
  }
  const run = (signal?: AbortSignal): ReturnType<typeof tool.execute> => {
    captured = false
    return tool.execute('test', {}, signal, undefined, ctx)
  }
  await assert.rejects(run(), /connect/)
  const noop = async (): Promise<void> => undefined
  current = {
    lost: new AbortController().signal,
    close: noop,
    authorize: async (): Promise<void> => {
      if (captured && revoked) throw Error('authorization revoked')
      if (captured && replace) current = undefined
    },
    topics: { change: noop },
    hub: {
      close: noop,
      call: async (name: string) => {
        assert.equal(name, 'display_screenshot')
        captures++
        captured = true
        return reply
      },
    },
  }
  ctx.model.input = ['text']
  await assert.rejects(run(), /image-capable/)
  ctx.model.input = ['image']
  await assert.rejects(run(AbortSignal.abort()), /abort/i)
  assert.equal(captures, 0)
  assert.deepEqual((await run()).content, [image])
  ctx.hasUI = true
  assert.deepEqual((await run(new AbortController().signal)).content, [image])
  reply = { isError: true, content: [summary] }
  await assert.rejects(run(), /failed/)
  for (const content of [
    [summary],
    [summary, summary],
    [{ ...image, mimeType: 'image/jpeg' }, summary],
    [image, image],
    [{ ...image, data: 'broken' }, summary],
    [{ ...image, data: `${data}!` }, summary],
  ]) {
    reply = { content }
    await assert.rejects(run(), /Invalid Lux capture/)
  }
  const large = Buffer.from(data, 'base64')
  large.writeUInt32BE(4096, 16)
  large.writeUInt32BE(4096, 20)
  reply = { content: [{ ...image, data: large.toString('base64') }, summary] }
  await assert.rejects(run(), /64 MiB/)
  reply = { content: [image, summary] }
  revoked = true
  await assert.rejects(run(), /authorization revoked/)
  revoked = false
  replace = true
  await assert.rejects(run(), /discarded/)
  assert.equal(captures, 12)
})
