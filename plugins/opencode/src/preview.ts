/** Check the structure of a returned Lux capture and render it as a text preview. */
import { promisify } from 'node:util'
import { crc32, inflate } from 'node:zlib'

const decompress = promisify(inflate)
const maxBytes = 64 * 1024 * 1024

/** The picture or its decoded scanlines exceed the 64 MiB preview budget. */
export class PreviewTooLarge extends Error {}

function requireValid(condition: boolean): asserts condition {
  if (!condition) {
    throw Error('Invalid Lux capture.')
  }
}

// The Display encodes non-interlaced, eight-bit RGBA with no ancillary chunks.
async function decode(bytes: Buffer) {
  requireValid(bytes.length >= 57)
  if (bytes.length > maxBytes) {
    throw new PreviewTooLarge()
  }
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

function paeth(left: number, up: number, diagonal: number) {
  const a = Math.abs(up - diagonal)
  const b = Math.abs(left - diagonal)
  const c = Math.abs(left + up - 2 * diagonal)
  return a <= b && a <= c ? left : b <= c ? up : diagonal
}

/**
 * Check the PNG structure of base64 `data`. Return the dimensions alone unless
 * both terminal bounds are supplied, then append a shaded thumbnail. Damaged,
 * unsupported or oversized pictures reject.
 */
export async function preview(data: string, columns = 0, rows = 0): Promise<string> {
  const { width, height, pixels, stride } = await decode(Buffer.from(data, 'base64'))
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
