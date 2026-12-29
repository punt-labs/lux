import assert from 'node:assert/strict'
import { chmod, mkdtemp, readdir, realpath, rm, stat, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { Preference } from './preference.ts'

await test('session intent survives restarts without crossing worktrees or forks', async (t: TestContext): Promise<void> => {
  const dir = await realpath(await mkdtemp(join(tmpdir(), 'lux-pi-')))
  t.after((): Promise<void> => rm(dir, { recursive: true }))
  const store = join(dir, 'pi')
  const first = new Preference(store, '/one', 'a')
  assert.equal(await first.read(), false)
  await first.save(true)
  assert.equal(await new Preference(store, '/one', 'a').read(), true)
  assert.equal(await new Preference(store, '/two', 'a').read(), false)
  assert.equal(await new Preference(store, '/one', 'fork').read(), false)
  await first.save(false)
  assert.equal(await new Preference(store, '/one', 'a').read(), false)
  const files = await readdir(store)
  assert.equal(files.length, 1)
  const path = join(store, files.join(''))
  assert.equal((await stat(path)).mode & 0o777, 0o600)
  await chmod(store, 0o755)
  await assert.rejects(first.read(), /Unsafe/)
  await chmod(store, 0o700)
  const redirect = join(dir, 'redirect')
  await symlink(store, redirect)
  await assert.rejects(new Preference(redirect, '/one', 'a').save(true), /Unsafe/)
  await chmod(path, 0o644)
  await assert.rejects(first.read(), /Unsafe/)
  await chmod(path, 0o600)
  await writeFile(path, 'invalid')
  await assert.rejects(first.read(), /Invalid/)
  await rm(path)
  await symlink(join(dir, 'input'), path)
  await writeFile(join(dir, 'input'), 'on')
  await assert.rejects(first.read(), { code: 'ELOOP' })
  await assert.rejects(new Preference(path, '/one', 'a').read(), /Unsafe/)
})
