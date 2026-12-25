import { accessSync, constants, realpathSync, statSync } from 'node:fs'
import { delimiter, dirname, isAbsolute, join, sep } from 'node:path'

type Tool =
  | 'git'
  | 'npm'
  | 'tar'
  | 'opencode'
  | 'claude'
  | 'tmux'
  | 'xdotool'
  | 'uv'
  | 'curl'
  | 'sleep'

function trusted(path: string) {
  const { uid, gid, mode } = statSync(path)
  const personal = uid === process.getuid?.() && gid === process.getgid?.()
  return (uid === 0 || uid === process.getuid?.()) && (mode & (personal ? 0o002 : 0o022)) === 0
}

/** Resolve before changing cwd or HOME. Ignore npm-injected bins and shared writable tools. */
export function executable(name: Tool, search = process.env.PATH ?? ''): string {
  for (const directory of search.split(delimiter)) {
    if (!isAbsolute(directory) || directory.split(sep).includes('node_modules')) {
      continue
    }
    try {
      const file = realpathSync(join(directory, name))
      if (
        trusted(directory) &&
        trusted(dirname(file)) &&
        trusted(file) &&
        statSync(file).isFile()
      ) {
        accessSync(file, constants.X_OK)
        return file
      }
    } catch {
      // A missing or inaccessible candidate does not prevent checking the next directory.
      continue
    }
  }
  throw Error(`Cannot find a trusted executable for ${name}`)
}
