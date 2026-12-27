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

/** Homebrew directories belong to this group, whose members can already sudo to root. */
const MACOS_ADMIN_GID = 80

type Ownership = { uid: number; gid: number; mode: number }
type Caller = { uid?: number; gid?: number; platform: NodeJS.Platform }

/** Say whether only root, the caller or a macOS administrator can replace a path. */
export function trusted({ uid, gid, mode }: Ownership, caller: Caller): boolean {
  if ((uid !== 0 && uid !== caller.uid) || (mode & 0o002) !== 0) {
    return false
  }
  if ((mode & 0o020) === 0) {
    return true
  }
  const personal = uid === caller.uid && gid === caller.gid
  return personal || (caller.platform === 'darwin' && gid === MACOS_ADMIN_GID)
}

function safe(path: string) {
  const caller = { uid: process.getuid?.(), gid: process.getgid?.(), platform: process.platform }
  return trusted(statSync(path), caller)
}

/** Resolve before changing cwd or HOME. Ignore npm-injected bins and shared writable tools. */
export function executable(name: Tool, search = process.env.PATH ?? ''): string {
  for (const directory of search.split(delimiter)) {
    if (!isAbsolute(directory) || directory.split(sep).includes('node_modules')) {
      continue
    }
    try {
      const file = realpathSync(join(directory, name))
      if (safe(directory) && safe(dirname(file)) && safe(file) && statSync(file).isFile()) {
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
