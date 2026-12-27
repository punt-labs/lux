import { createHash, randomUUID } from 'node:crypto'
import { constants, type Stats } from 'node:fs'
import { lstat, mkdir, open, realpath, rename, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

/** One explicit choice per canonical checkout and Pi conversation, outside repository control. */
export class PrivateFile {
  readonly #directory: string
  readonly #path: string

  constructor(directory: string, checkout: string, session: string, kind: 'connection' | 'topics' | 'wake') {
    const key = createHash('sha256')
      .update(JSON.stringify([checkout, session]))
      .digest('hex')
    this.#directory = directory
    this.#path = join(directory, `${key}.${kind}`)
  }

  #private(stat: Stats): boolean {
    return stat.uid === process.getuid?.() && (stat.mode & 0o077) === 0
  }

  async #verify(): Promise<void> {
    const dir = await lstat(this.#directory)
    if (!dir.isDirectory() || !this.#private(dir) || (await realpath(this.#directory)) !== this.#directory) {
      throw Error('Unsafe Lux preference directory')
    }
  }

  async read(): Promise<string | undefined> {
    let value: string
    try {
      await this.#verify()
      const file = await open(this.#path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
      try {
        const stat = await file.stat()
        if (!stat.isFile() || !this.#private(stat)) throw Error('Unsafe Lux preference file')
        value = await file.readFile('utf8')
      } finally {
        await file.close()
      }
    } catch (error) {
      if (error instanceof Error && 'code' in error && error.code === 'ENOENT') return undefined
      throw error
    }
    return value
  }

  async save(value: string): Promise<void> {
    await mkdir(this.#directory, { recursive: true, mode: 0o700 })
    await this.#verify()
    const temp = `${this.#path}.${randomUUID()}`
    try {
      await writeFile(temp, value, { mode: 0o600, flag: 'wx', flush: true })
      await rename(temp, this.#path)
    } finally {
      await rm(temp, { force: true })
    }
  }
}

export class Preference {
  readonly #file: PrivateFile
  constructor(
    directory: string,
    checkout: string,
    session: string,
    kind: 'connection' | 'wake' = 'connection',
  ) {
    this.#file = new PrivateFile(directory, checkout, session, kind)
  }
  async read(): Promise<boolean> {
    const value = (await this.#file.read()) ?? 'off'
    if (value !== 'on' && value !== 'off') throw Error('Invalid Lux connection preference')
    return value === 'on'
  }
  save(on: boolean): Promise<void> {
    return this.#file.save(on ? 'on' : 'off')
  }
}
