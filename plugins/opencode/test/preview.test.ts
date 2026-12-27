import assert from 'node:assert/strict'
import { chmod, link, mkdir, mkdtemp, rm, symlink, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import test from 'node:test'
import { crc32, deflateSync } from 'node:zlib'
import { formatResult } from '../src/results.ts'
import { capture as readPng, existingCaptures, expectedDirectory, preview } from '../src/preview.ts'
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

test('a capture must have a new name and pass the private PNG checks', async (t) => {
  const root = await mkdtemp(join(process.cwd(), '.capture-'))
  const original = process.env.LUX_SOCKET
  process.env.LUX_SOCKET = join(root, 'display.sock')
  t.after(async () => {
    if (original === undefined) {
      delete process.env.LUX_SOCKET
    } else {
      process.env.LUX_SOCKET = original
    }
    await rm(root, { recursive: true })
  })
  const dir = join(root, 'screenshots')
  const before = await existingCaptures()
  assert.equal(before.size, 0)
  await writeFile(dir, 'not a directory')
  await assert.rejects(existingCaptures(), /Cannot check/)
  await rm(dir)
  await mkdir(dir, { mode: 0o700 })
  const path = join(dir, 'lux-screenshot-123abc_d.png')
  await writeFile(path, png(), { mode: 0o600 })
  assert.deepEqual(await readPng(path, before), png())
  await assert.rejects(readPng(path, await existingCaptures()), /Invalid/)
})

test('a thin bright frame on the dark Lux canvas remains visible in a thumbnail', async (t) => {
  const root = await mkdtemp(join(process.cwd(), '.capture-'))
  const original = process.env.LUX_SOCKET
  process.env.LUX_SOCKET = join(root, 'display.sock')
  t.after(async () => {
    if (original === undefined) {
      delete process.env.LUX_SOCKET
    } else {
      process.env.LUX_SOCKET = original
    }
    await rm(root, { recursive: true })
  })
  const dir = join(root, 'screenshots')
  await mkdir(dir, { mode: 0o700 })
  const path = join(dir, 'lux-screenshot-123abc_d.png')
  const header = Buffer.from('00000100000000400806000000', 'hex')
  const body = Buffer.alloc(1025 * 64)
  for (let y = 0; y < 64; y++) {
    for (let x = 0; x < 256; x++) {
      body.writeUInt32BE(x === 64 ? 0x00dfffff : 0x232426ff, 1025 * y + 1 + x * 4)
    }
  }
  await writeFile(
    path,
    Buffer.concat([
      Buffer.from('89504e470d0a1a0a', 'hex'),
      chunk('IHDR', header),
      chunk('IDAT', deflateSync(body)),
      chunk('IEND', Buffer.alloc(0)),
    ]),
    { mode: 0o600 },
  )
  const row = (await preview(path, 12, 6)).split('\n')[1]!
  assert.notEqual(row[3], row[0])
})

const capture = (text: string, isError = false) =>
  formatResult('display_screenshot', {
    content: [{ type: 'text', text }],
    isError,
  })

test('macOS expands only the system aliases for screenshot directories', () => {
  assert.equal(
    expectedDirectory('/var/folders/x/screenshots', 'darwin'),
    '/private/var/folders/x/screenshots',
  )
  assert.equal(expectedDirectory('/tmp/screenshots', 'darwin'), '/private/tmp/screenshots')
  assert.equal(
    expectedDirectory('/var/folders/x/screenshots', 'linux'),
    '/var/folders/x/screenshots',
  )
  assert.equal(expectedDirectory('/various/screenshots', 'darwin'), '/various/screenshots')
})

test('only a private local Lux PNG is previewable; revalidate after RPC', async (t) => {
  const root = await mkdtemp(join(process.cwd(), '.capture-'))
  const original = process.env.LUX_SOCKET
  process.env.LUX_SOCKET = join(root, 'display.sock')
  t.after(async () => {
    if (original === undefined) {
      delete process.env.LUX_SOCKET
    } else {
      process.env.LUX_SOCKET = original
    }
    await rm(root, { recursive: true })
  })
  const dir = join(root, 'screenshots')
  await mkdir(dir, { mode: 0o700 })
  const path = join(dir, 'lux-screenshot-123abc_d.png')
  await writeFile(path, png(), { mode: 0o600 })
  const { preview: file, ...result } = await capture(path)
  assert.equal(file, path)
  assert.equal(result.error, false)
  assert.ok(!JSON.stringify(result).includes(root))
  assert.match(await preview(path, 22, 10), /2 × 1.*\n █/)
  const alerts: string[] = []
  const route = { type: 'session', sessionID: 'a' }
  const ctx = {
    renderer: { width: 80, height: 24 },
    ui: {
      router: { current: () => route },
      dialog: { alert: ({ message }: { message: string }) => alerts.push(message) },
    },
  } as unknown as Plugin.Context
  const formatted = await capture(path)
  await present(ctx, formatted, 'a')
  assert.deepEqual(alerts, ['2 × 1 PNG\n █'])
  const pending = present(ctx, formatted, 'a')
  route.sessionID = 'b'
  await pending
  assert.equal(alerts.length, 1)
  assert.match((await capture(join(dir, 'lux-screenshot-abcd1234.png'))).text, /missing/)
  const alias = join(dir, 'lux-screenshot-abcdefgh.png')
  await symlink(path, alias)
  for (const bad of [
    alias,
    `${dir}/../screenshots/lux-screenshot-123abc_d.png`,
    `${path}\nother`,
    join(root, 'lux-screenshot-123abc_d.png'),
    join(dir, 'missing.png'),
  ]) {
    const failed = await capture(bad)
    assert.equal(failed.error, true)
    assert.ok(!JSON.stringify(failed).includes(root))
  }
  await chmod(path, 0o644)
  assert.equal((await capture(path)).preview, undefined)
  await present(ctx, formatted, 'b')
  assert.match(alerts.at(-1)!, /no longer available/)
  assert.ok(!alerts.join('').includes(root))
  await chmod(path, 0o600)
  await writeFile(path, png(6016, 3384))
  const large = await capture(path)
  assert.equal(large.error, false)
  assert.equal(large.preview, undefined)
  assert.match(large.history, /Captured.*preview unavailable/)
  assert.match(large.text, /size limit/)
  for (const data of [Buffer.from('private'), png(50000), png().subarray(0, -1)]) {
    await writeFile(path, data)
    assert.equal((await capture(path)).preview, undefined)
    await assert.rejects(preview(path, 80, 24))
  }
  await writeFile(path, png())
  await link(path, join(root, 'other.png'))
  await assert.rejects(preview(path, 80, 24))
})

test('relative Display socket never causes a read from the terminal working directory', async (t) => {
  const original = process.env.LUX_SOCKET
  process.env.LUX_SOCKET = 'run/display.sock'
  t.after(() => {
    if (original === undefined) {
      delete process.env.LUX_SOCKET
    } else {
      process.env.LUX_SOCKET = original
    }
  })
  const result = await capture('run/screenshots/lux-screenshot-abcd1234.png')
  assert.equal(result.error, false)
  assert.equal(result.preview, undefined)
  assert.match(result.history, /preview unavailable/)
})

test('remote capture succeeds even if the terminal cannot preview it', async () => {
  const result = await capture('/remote/private/screenshots/lux-screenshot-123abc_d.png')
  assert.equal(result.error, false)
  assert.match(result.history, /Captured.*preview unavailable/)
  assert.equal(result.preview, undefined)
  assert.doesNotMatch(JSON.stringify(result), /private/)
})

test('capture diagnostics distinguish busy, late, remote, missing and offline without leaking paths', async () => {
  for (const [message, reason] of [
    ['a screenshot is already waiting for the next frame', /busy/i],
    ['error: timeout', /may still/i],
    ['not running', /not running/i],
    ['/remote/private.png', /local/i],
    ['error: cannot write /private', /failed/i],
  ] as const) {
    const result = await capture(message, !message.startsWith('/'))
    assert.equal(result.error, true)
    assert.match(result.text, reason)
    assert.doesNotMatch(JSON.stringify(result), /private/)
  }
})
