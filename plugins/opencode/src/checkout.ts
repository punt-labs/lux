import { execFile } from 'node:child_process'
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
