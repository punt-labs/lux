/** Validate private Lux screenshot files and render local text previews without sending pixels over RPC. */
import { constants } from 'node:fs'
import { lstat, open, readdir, realpath } from 'node:fs/promises'
import { basename, dirname, isAbsolute, join } from 'node:path'
import { promisify } from 'node:util'
import { crc32, inflate } from 'node:zlib'

const decompress = promisify(inflate)
const maxBytes = 64 * 1024 * 1024

/** The file or its decoded scanlines exceed the 64 MiB preview budget. */
export class PreviewTooLarge extends Error {}

/** Predict the canonical directory, allowing only the macOS `/tmp` and `/var` system aliases. */
export function expectedDirectory(dir: string, platform = process.platform) {
  return platform === 'darwin' ? dir.replace(/^\/(tmp|var)\//, '/private/$1/') : dir
}

function requireValid(condition: boolean): asserts condition {
  if (!condition) {
    throw Error('Invalid Lux capture.')
  }
}

// Mirror DisplayPaths and ScreenshotWriter. Never use a directory supplied by the reply.
function directory() {
  const { LUX_SOCKET, XDG_RUNTIME_DIR, USER } = process.env
  if (LUX_SOCKET) {
    return join(dirname(LUX_SOCKET), 'screenshots')
  }
  return join(
    XDG_RUNTIME_DIR ? join(XDG_RUNTIME_DIR, 'lux') : `/tmp/lux-${USER ?? 'unknown'}`,
    'screenshots',
  )
}

/**
 * Recognize a Display capture path outside the local preview directory by
 * shape alone. Relative paths belong to the Display's working directory.
 * A match permits reporting the capture, never opening the file.
 */
export function remoteCapture(path: string) {
  return (
    (!isAbsolute(path) || dirname(path) !== directory()) &&
    path === join(dirname(path), basename(path)) &&
    basename(dirname(path)) === 'screenshots' &&
    /^lux-screenshot-[a-z0-9_]{8}\.png$/.test(basename(path))
  )
}

/** Remember existing capture names without relying on filesystem clock resolution. */
export async function existingCaptures(): Promise<ReadonlySet<string>> {
  try {
    return new Set(await readdir(directory()))
  } catch (error) {
    if (error instanceof Error && 'code' in error && error.code === 'ENOENT') {
      return new Set()
    }
    throw Error('Cannot check the Lux capture directory.', { cause: error })
  }
}

async function readCapture(path: string) {
  const dir = directory()
  const uid = process.getuid?.()
  requireValid(
    uid !== undefined &&
      isAbsolute(dir) &&
      path === join(dir, basename(path)) &&
      /^lux-screenshot-[a-z0-9_]{8}\.png$/.test(basename(path)),
  )
  const folder = await lstat(dir)
  requireValid(folder.isDirectory() && folder.uid === uid && !(folder.mode & 0o077))
  requireValid((await realpath(dir)) === expectedDirectory(dir))
  const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const stat = await file.stat()
    requireValid(
      stat.isFile() &&
        stat.uid === uid &&
        stat.nlink === 1 &&
        !(stat.mode & 0o077) &&
        stat.size >= 57,
    )
    if (stat.size > maxBytes) {
      throw new PreviewTooLarge()
    }
    const bytes = Buffer.alloc(stat.size)
    let offset = 0
    while (offset < bytes.length) {
      const { bytesRead } = await file.read(bytes, offset, bytes.length - offset)
      requireValid(bytesRead > 0)
      offset += bytesRead
    }
    return bytes
  } finally {
    await file.close()
  }
}

// RawFrame.write_png emits non-interlaced, eight-bit RGBA with no ancillary chunks.
async function decode(bytes: Buffer) {
  requireValid(bytes.subarray(0, 8).toString('hex') === '89504e470d0a1a0a')
  const width = bytes.readUInt32BE(16)
  const height = bytes.readUInt32BE(20)
  const stride = width * 4 + 1
  requireValid(width > 0 && height > 0 && width <= 16384 && height <= 16384)
  if (stride * height > maxBytes) {
    throw new PreviewTooLarge()
  }
  const chunks: Buffer[] = []
  let offset = 8
  while (true) {
    const length = bytes.readUInt32BE(offset)
    const end = offset + length + 8
    requireValid(
      end + 4 <= bytes.length && crc32(bytes.subarray(offset + 4, end)) === bytes.readUInt32BE(end),
    )
    const type = bytes.toString('latin1', offset + 4, offset + 8)
    if (offset === 8) {
      requireValid(
        type === 'IHDR' && length === 13 && bytes.toString('hex', 24, 29) === '0806000000',
      )
    } else if (type === 'IEND') {
      requireValid(!length && end + 4 === bytes.length)
      break
    } else {
      requireValid(type === 'IDAT' && chunks.length < 4096)
      chunks.push(bytes.subarray(offset + 8, end))
    }
    offset = end + 4
  }
  const pixels = await decompress(Buffer.concat(chunks), { maxOutputLength: stride * height })
  requireValid(pixels.length === stride * height)
  for (let i = 0; i < pixels.length; i += stride) {
    requireValid(pixels[i]! <= 4)
  }
  return { width, height, pixels, stride }
}

/** Read and validate the very same bytes returned to an authorized image client. */
export async function capture(path: string, existing: ReadonlySet<string>): Promise<Buffer> {
  requireValid(!existing.has(basename(path)))
  const bytes = await readCapture(path)
  await decode(bytes)
  return bytes
}

function paeth(left: number, up: number, diagonal: number) {
  const a = Math.abs(up - diagonal)
  const b = Math.abs(left - diagonal)
  const c = Math.abs(left + up - 2 * diagonal)
  return a <= b && a <= c ? left : b <= c ? up : diagonal
}

/**
 * Check ownership, permissions and PNG structure on each read. Return the
 * dimensions alone unless both terminal bounds are supplied, then append a
 * shaded thumbnail. Unsafe, missing, unsupported or oversized files reject.
 */
export async function preview(path: string, columns = 0, rows = 0): Promise<string> {
  const { width, height, pixels, stride } = await decode(await readCapture(path))
  const title = `${width} × ${height} PNG`
  if (!columns || !rows) {
    return title
  }
  const scale = Math.min(1, columns / width, (2 * rows) / height)
  const w = Math.max(1, Math.floor(width * scale))
  const h = Math.max(1, Math.floor((height * scale) / 2))
  const lines = [title]
  for (let y = 0; y < h; y++) {
    const bottom = Math.floor(((y + 1) * height) / h)
    const top = Math.floor((y * height) / h)
    const sums = new Float64Array(w)
    const light = new Uint8Array(w)
    const dark = new Uint8Array(w).fill(255)
    for (let row = top; row < bottom; row++) {
      const start = row * stride
      const filter = pixels[start]!
      for (let i = start + 1; filter && i < start + stride; i++) {
        const left = i > start + 4 ? pixels[i - 4]! : 0
        const up = row ? pixels[i - stride]! : 0
        const diagonal = row && i > start + 4 ? pixels[i - stride - 4]! : 0
        pixels[i] =
          pixels[i]! +
          (filter === 1
            ? left
            : filter === 2
              ? up
              : filter === 3
                ? Math.floor((left + up) / 2)
                : paeth(left, up, diagonal))
      }
      for (let x = 0; x < width; x++) {
        const i = start + 1 + x * 4
        const column = Math.floor((x * w) / width)
        const tone = (pixels[i]! + 2 * pixels[i + 1]! + pixels[i + 2]!) / 4
        sums[column]! += tone
        light[column] = Math.max(light[column]!, tone)
        dark[column] = Math.min(dark[column]!, tone)
      }
    }
    lines.push(
      Array.from(sums, (sum, x) => {
        const count =
          (bottom - top) * (Math.ceil(((x + 1) * width) / w) - Math.ceil((x * width) / w))
        // Preserve thin highlights on dark canvases and ink on light ones.
        // A straight average loses borders and small text entirely at 4K.
        const mean = sum / count
        const edge = mean < 128 ? light[x]! : dark[x]!
        return ' .:░▒▓█'[Math.round(((mean + edge) * 3) / 255)]
      }).join(''),
    )
  }
  return lines.join('\n')
}
