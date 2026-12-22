import { execFile } from 'node:child_process'
import { watch, type FSWatcher } from 'node:fs'
import { lstat, realpath } from 'node:fs/promises'
import { join } from 'node:path'
import { promisify } from 'node:util'
import { Refusal } from './sessions.ts'

const run = promisify(execFile)

export async function checkout(directory: string): Promise<string> {
  // A linked worktree can have the main checkout's OpenCode project ID.
  // Resolve the directory that actually owns the conversation.
  try {
    const env = { ...process.env }
    for (const key of ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR']) delete env[key]
    const { stdout } = await run('git', ['rev-parse', '--show-toplevel'], { cwd: directory, timeout: 5000, env })
    return await realpath(stdout.replace(/\n$/, ''))
  } catch { throw new Refusal('Lux requires a local Git checkout.') }
}

export async function active(root: string): Promise<boolean> {
  async function present(marker: string) {
    try {
      const path = join(root, '.punt-labs', marker)
      if (!(await lstat(path)).isFile() || await realpath(path) !== path) {
        throw new Refusal('Invalid Lux checkout activation marker.')
      }
      return true
    }
    catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') return false
      throw new Refusal('Cannot read Lux checkout activation.')
    }
  }
  return !await present('lux/opt-out') && !await present('local/lux/disabled') &&
    (await present('lux/enabled') || await present('local/lux/enabled'))
}

// Watch parent directories so atomic renames and short-lived opt-outs retire
// the old generation even if the final marker looks unchanged. A missing
// directory is covered by the watch on its closest existing ancestor.
export function monitor(root: string, revoke: () => void): () => void {
  const watches: FSWatcher[] = []
  let closed = false
  const clear = () => { for (const w of watches.splice(0)) w.close() }
  const close = () => { closed = true; clear() }
  const targets = [
    ['', ['.punt-labs']], ['.punt-labs', ['local', 'lux']], ['.punt-labs/local', ['lux']],
    ['.punt-labs/lux', ['enabled', 'opt-out']], ['.punt-labs/local/lux', ['enabled', 'disabled']],
  ] as const
  function attach() {
    for (const [subdir, markers] of targets) {
      try {
        const watcher = watch(join(root, subdir), { persistent: false }, (_, filename) => {
          if (closed || (filename && !markers.some(name => name === filename))) return
          if (filename && subdir.endsWith('/lux')) return revoke()
          // Other tools also create .punt-labs/local. Re-arm the newly
          // reachable directories and check actual policy before retiring.
          clear()
          try { attach() } catch { revoke(); return }
          void active(root).then(enabled => { if (!enabled && !closed) revoke() }, revoke)
        })
        watcher.once('error', revoke)
        watches.push(watcher)
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') continue
        close()
        throw new Refusal('Cannot monitor Lux checkout activation.')
      }
    }
  }
  attach()
  return close
}
