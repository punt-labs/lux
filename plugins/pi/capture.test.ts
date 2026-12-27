import assert from 'node:assert/strict'
import { mkdir, mkdtemp, realpath, rm, writeFile, truncate } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { screenshot } from './capture.ts'
import type { Owner } from './session.ts'

await test('screenshot requires fresh consent and a verified local PNG for the same owner', async (t: TestContext): Promise<void> => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-pi-image-')))
  const original = process.env.LUX_SOCKET
  t.after(async (): Promise<void> => {
    if (original === undefined) delete process.env.LUX_SOCKET
    else process.env.LUX_SOCKET = original
    await rm(root, { recursive: true, force: true })
  })
  process.env.LUX_SOCKET = join(root, 'display.sock')
  const folder = join(root, 'screenshots')
  await mkdir(folder, { mode: 0o700 })
  let path = join(folder, 'lux-screenshot-123abc_d.png')
  const data =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wHwAEAQH/cetH5QAAAABJRU5ErkJggg=='
  await writeFile(path, Buffer.from(data, 'base64'), { mode: 0o600 })
  let current: Owner | undefined
  const tool = screenshot((): Owner | undefined => current)
  let allowed = false
  let confirmations = 0
  let captures = 0
  let replace = false
  let failed = false
  let fresh = false
  let size = 0
  let mode = 0o600
  let transmit = true
  let redact = false
  let swap = false
  const ctx = {
    hasUI: true,
    model: { input: ['image'] },
    ui: {
      confirm: async (title: string): Promise<boolean> => {
        if (title === 'Send this PNG to the model?') {
          if (redact) await rm(path)
          if (swap)
            await writeFile(
              path,
              Buffer.from(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAX+XDSwAAAABJRU5ErkJggg==',
                'base64',
              ),
            )
          return transmit
        }
        assert.match(title, /entire Lux Display/)
        confirmations++
        return allowed
      },
    },
  }
  const run = (signal?: AbortSignal): ReturnType<typeof tool.execute> =>
    tool.execute('test', {}, signal, undefined, ctx)
  await assert.rejects(run(), /connect/)
  const noop = async (): Promise<void> => undefined
  current = {
    lost: new AbortController().signal,
    close: noop,
    authorize: noop,
    topics: { change: noop, mayReceive: (): boolean => false },
    hub: {
      close: noop,
      call: async (name: string) => {
        assert.equal(name, 'display_screenshot')
        captures++
        if (fresh) {
          path = join(folder, `lux-screenshot-${String(captures).padStart(8, '0')}.png`)
          await writeFile(path, Buffer.from(data, 'base64'), { mode })
          if (size) await truncate(path, size)
        }
        if (replace) current = undefined
        return { isError: failed, content: [{ type: 'text', text: path }] }
      },
    },
  }
  ctx.hasUI = false
  await assert.rejects(run(), /interactive/)
  ctx.hasUI = true
  ctx.model.input = ['text']
  await assert.rejects(run(), /image-capable/)
  ctx.model.input = ['image']
  await assert.rejects(run(), /declined/)
  assert.equal(captures, 0)
  allowed = true
  failed = true
  await assert.rejects(run(), /failed/)
  failed = false
  await assert.rejects(run(), /Invalid Lux capture/)
  await rm(path)
  await assert.rejects(run(), { message: 'Invalid Lux capture. No image was shared.' })
  fresh = true
  size = 64 * 1024 * 1024 + 1
  await assert.rejects(run(), /64 MiB/)
  size = 0
  transmit = false
  await assert.rejects(run(), /declined/)
  transmit = true
  const result = await run(new AbortController().signal)
  assert.deepEqual(result.content, [{ type: 'image', mimeType: 'image/png', data }])
  redact = true
  await assert.rejects(run(), /No image was shared/)
  redact = false
  swap = true
  await assert.rejects(run(), /Capture changed/)
  swap = false
  mode = 0o644
  await assert.rejects(run(), /Invalid Lux capture/)
  mode = 0o600
  replace = true
  await assert.rejects(run(), /discarded/)
  assert.equal(confirmations, 11)
  assert.equal(captures, 10)
})
