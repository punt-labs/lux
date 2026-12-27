/** Resolve the worktree that owns Lux activation and watch its policy files. */
import { execFile } from 'node:child_process'
import { lstatSync, watch, type FSWatcher } from 'node:fs'
import { lstat, realpath } from 'node:fs/promises'
import { join, sep } from 'node:path'
import { promisify } from 'node:util'
import { Refusal } from './sessions.ts'

const run = promisify(execFile)

/**
 * Return the canonical Git root for the conversation directory. Linked worktrees
 * can share an OpenCode project ID. A failed lookup refuses access to Lux.
 */
export async function checkout(directory: string): Promise<string> {
  try {
    const env = { ...process.env }
    for (const key of ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR']) {
      delete env[key]
    }
    const { stdout } = await run('git', ['rev-parse', '--show-toplevel'], {
      cwd: directory,
      timeout: 5000,
      env,
    })
    return await realpath(stdout.replace(/\n$/, ''))
  } catch {
    throw new Refusal('Lux requires a local Git checkout.')
  }
}

/**
 * Require a project or local enable marker. Project opt-out and local disable
 * take precedence. Reject unreadable markers, redirects and non-regular files.
 */
export async function active(root: string): Promise<boolean> {
  async function present(marker: string) {
    try {
      const path = join(root, '.punt-labs', marker)
      if (!(await lstat(path)).isFile() || (await realpath(path)) !== path) {
        throw new Refusal('Invalid Lux checkout activation marker.')
      }
      return true
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
        return false
      }
      throw new Refusal('Cannot read Lux checkout activation.')
    }
  }
  return (
    !(await present('lux/opt-out')) &&
    !(await present('local/lux/disabled')) &&
    ((await present('lux/enabled')) || (await present('local/lux/enabled')))
  )
}

/** Darwin can deliver the creation of an existing enable marker after watch starts. */
function enableStamp(directory: string): string | undefined {
  const file = lstatSync(join(directory, 'enabled'), { bigint: true, throwIfNoEntry: false })
  return file?.isFile() ? `${file.dev}:${file.ino}:${file.ctimeNs}` : undefined
}

/**
 * Return a disposer for watches on marker directories and their ancestors.
 * Named opt-outs revoke immediately, even if a short-lived opt-out has
 * disappeared. Setup failures throw; later watch errors trigger revocation.
 */
export function monitor(root: string, revoke: () => void): () => void {
  const watches = new Map<string, { watcher: FSWatcher; identity: string }>()
  // Keep at most one previous stream per marker directory. Closing it in
  // the parent rename callback can discard an already queued opt-out.
  const draining = new Map<string, () => void>()
  const handOver = (path: string, watcher: FSWatcher): void => {
    draining.get(path)?.()
    const finish = (): void => {
      clearTimeout(expiry)
      watcher.close()
      draining.delete(path)
    }
    const expiry = setTimeout(finish, 400).unref()
    draining.set(path, finish)
  }
  let closed = false
  let timer: ReturnType<typeof setTimeout> | undefined
  const clear = () => {
    for (const { watcher } of watches.values()) {
      watcher.close()
    }
    watches.clear()
    for (const finish of draining.values()) {
      finish()
    }
  }
  const close = () => {
    closed = true
    clearTimeout(timer)
    clear()
  }
  const retire = (): void => {
    if (!closed) {
      close()
      revoke()
    }
  }
  // fs.watch can miss a directory created before the native stream starts.
  // Recheck the actual policy even if the parent never reports the new child.
  const verify = (): void => {
    try {
      attach()
    } catch {
      retire()
      return
    }
    void active(root).then((enabled: boolean): void => {
      if (!enabled) {
        retire()
      } else if (!closed) {
        timer = setTimeout(verify, 400).unref()
      }
    }, retire)
  }
  const targets = [
    ['', ['.punt-labs']],
    ['.punt-labs', ['local', 'lux']],
    ['.punt-labs/local', ['lux']],
    ['.punt-labs/lux', ['enabled', 'opt-out']],
    ['.punt-labs/local/lux', ['enabled', 'disabled']],
  ] as const
  function attach(replaced?: string): void {
    for (const [subdir, markers] of targets) {
      const path = join(root, subdir)
      const current = watches.get(path)
      try {
        const dir = lstatSync(path, { bigint: true, throwIfNoEntry: false })
        if (!dir) {
          if (current) {
            handOver(path, current.watcher)
          }
          watches.delete(path)
          continue
        }
        if (!dir.isDirectory()) {
          throw new Refusal('Invalid Lux marker directory.')
        }
        const identity = `${dir.dev}:${dir.ino}:${dir.birthtimeNs}`
        // A deleted directory loses its kernel watch even if the filesystem
        // immediately reuses its inode. Refresh only the renamed subtree.
        const retired = replaced && (path === replaced || path.startsWith(replaced + sep))
        if (!retired && current?.identity === identity) {
          continue
        }
        const initial = subdir.endsWith('/lux') ? enableStamp(path) : undefined
        const watcher = watch(path, { persistent: false }, (event, filename) => {
          if (closed || (filename && !markers.some((name) => name === filename))) {
            return
          }
          if (watches.get(path)?.watcher !== watcher && !subdir.endsWith('/lux')) {
            return
          }
          try {
            if (filename && subdir.endsWith('/lux')) {
              if (filename !== 'enabled' || !initial || enableStamp(path) !== initial) {
                return retire()
              }
            }
            // Other tools also create .punt-labs/local. Re-arm the newly
            // reachable directories and check actual policy before retiring.
            attach(event === 'rename' && filename ? join(path, filename) : undefined)
          } catch {
            retire()
            return
          }
          void active(root).then((enabled: boolean): void => {
            if (!enabled) {
              retire()
            }
          }, retire)
        })
        watcher.once('error', retire)
        watches.set(path, { watcher, identity })
        if (current) {
          handOver(path, current.watcher)
        }
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
          continue
        }
        clear()
        throw new Refusal('Cannot monitor Lux checkout activation.')
      }
    }
  }
  attach()
  timer = setTimeout(verify, 400).unref()
  return close
}
