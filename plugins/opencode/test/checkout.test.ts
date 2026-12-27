import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir, mkdtemp, realpath, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { active, checkout, monitor } from '../src/checkout.ts'
import { setTimeout as delay } from 'node:timers/promises'

test('linked checkout does not inherit another worktree’s activation', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'lux-policy-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  // active() requires a canonical checkout, including on macOS where /var is a symlink.
  const main = join(await realpath(root), 'main')
  const linked = join(root, 'linked')
  const git = (...args: string[]) =>
    execFileSync(executable('git'), args, {
      cwd: root,
      env: { PATH: process.env.PATH, HOME: root },
    })
  git('init', '-q', main)
  git(
    '-C',
    main,
    '-c',
    'user.name=Test',
    '-c',
    'user.email=test@example.com',
    'commit',
    '-q',
    '--allow-empty',
    '-m',
    'test',
  )
  git('-C', main, 'worktree', 'add', '-q', '--detach', linked)
  const enable = async (dir: string, marker: string) => {
    await mkdir(join(dir, '.punt-labs', marker, '..'), { recursive: true })
    await writeFile(join(dir, '.punt-labs', marker), '')
  }
  await enable(main, 'lux/enabled')
  await mkdir(join(linked, 'sub'))
  const local = await checkout(join(linked, 'sub'))
  assert.equal(await active(local), false)
  await enable(linked, 'local/lux/enabled')
  assert.equal(await active(local), true)
  await enable(linked, 'lux/opt-out')
  assert.equal(await active(local), false)
  assert.equal(await active(main), true)
  await enable(main, 'local/lux/disabled')
  assert.equal(await active(main), false)
  await assert.rejects(checkout(join(root, 'missing')), /checkout/)
})

test('a symlink cannot borrow enablement from a different checkout', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'lux-policy-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, 'other/lux'), { recursive: true })
  await writeFile(join(root, 'other/lux/enabled'), '')
  await symlink(join(root, 'other'), join(root, '.punt-labs'))
  await assert.rejects(active(root), /activation/)
})

test('dangling opt-out cannot fall through to an enabled marker', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, '.punt-labs/lux'), { recursive: true })
  await writeFile(join(root, '.punt-labs/lux/enabled'), '')
  await symlink(join(root, 'absent'), join(root, '.punt-labs/lux/opt-out'))
  await assert.rejects(active(root), /activation/)
})

test('new local settings for another tool leave a project owner live and monitored', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, '.punt-labs/lux'), { recursive: true })
  await writeFile(join(root, '.punt-labs/lux/enabled'), '')
  let revoked = false
  const close = monitor(root, () => {
    revoked = true
  })
  t.after(close)
  await mkdir(join(root, '.punt-labs/local/biff'), { recursive: true })
  await delay(100)
  assert.equal(revoked, false)
  await mkdir(join(root, '.punt-labs/local/lux'))
  await writeFile(join(root, '.punt-labs/local/lux/display.local.md'), 'display: on')
  await delay(100)
  assert.equal(revoked, false)
  await writeFile(join(root, '.punt-labs/local/lux/disabled'), '')
  for (let i = 0; !revoked && i < 50; i++) {
    await delay(20)
  }
  assert.equal(revoked, true)
})
