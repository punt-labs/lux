import assert from 'node:assert/strict'
import { lstat, readFile } from 'node:fs/promises'
import { basename, join } from 'node:path'

/** Select a private demo directory directly under the trusted parent, without listing it. */
export async function privateStack(
  parent: string,
  requested: string,
): Promise<{ root: string; state: unknown }> {
  const name = basename(requested)
  const guidance = 'Supply the private root printed by make demo-stack'
  assert.match(name, /^lux-demo-[\w-]+$/, guidance)
  const root = join(parent, name)
  assert.equal(requested, root, guidance)
  const directory = await lstat(root)
  assert.ok(
    directory.isDirectory() && directory.uid === process.getuid?.() && (directory.mode & 0o077) === 0,
    guidance,
  )
  const file = join(root, 'state.json')
  assert.ok((await lstat(file)).isFile(), 'Expected a regular demo state file')
  const state: unknown = JSON.parse(await readFile(file, 'utf8'))
  return { root, state }
}
