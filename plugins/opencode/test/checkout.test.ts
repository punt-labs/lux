import { executable } from '../scripts/executable.ts'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import { mkdir, mkdtemp, realpath, rename, rm, symlink, writeFile } from 'node:fs/promises'
import { syncBuiltinESMExports } from 'node:module'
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

test('a missed directory notification cannot leave a disabled checkout live', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  const project = join(root, '.punt-labs/lux')
  const local = join(root, '.punt-labs/local/lux')
  await mkdir(project, { recursive: true })
  await writeFile(join(project, 'enabled'), '')
  // Suppress all native change notifications, including directory creation.
  const watcher = t.mock.method(fs, 'watch')
  syncBuiltinESMExports()
  t.after(() => {
    watcher.mock.restore()
    syncBuiltinESMExports()
  })
  let revocations = 0
  const close = monitor(root, (): void => {
    revocations++
  })
  t.after(close)
  for (const call of watcher.mock.calls) {
    call.result?.removeAllListeners('change')
  }
  await delay(500)
  assert.equal(revocations, 0)
  await mkdir(local, { recursive: true })
  await writeFile(join(local, 'disabled'), '')
  await delay(800)
  assert.equal(revocations, 1)
  close()
  await delay(400)
  assert.equal(revocations, 1)
})

test('after a missed parent change, a transient disable still revokes immediately', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, '.punt-labs/lux'), { recursive: true })
  await writeFile(join(root, '.punt-labs/lux/enabled'), '')
  const local = join(root, '.punt-labs/local/lux')
  const watcher = t.mock.method(fs, 'watch')
  syncBuiltinESMExports()
  t.after(() => {
    watcher.mock.restore()
    syncBuiltinESMExports()
  })
  let revoked = false
  const close = monitor(root, (): void => {
    revoked = true
  })
  t.after(close)
  for (const call of watcher.mock.calls) {
    call.result?.removeAllListeners('change')
  }
  await mkdir(local, { recursive: true })
  await delay(900)
  const child = watcher.mock.calls.find(
    (call) => call.arguments[0] === local && call.result,
  )?.result
  assert.ok(child, 'missing watcher for the new directory')
  assert.equal(revoked, false)
  // The file is gone before the native event arrives: only the watch can tell.
  child.emit('change', 'rename', 'disabled')
  assert.equal(revoked, true)
})

for (const live of [false, true]) {
  test(`a parent rename replaces a watch without dropping a queued disable (live=${live})`, async (t) => {
    const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
    t.after(() => rm(root, { recursive: true, force: true }))
    const parent = join(root, '.punt-labs')
    const local = join(parent, 'local/lux')
    const project = join(parent, 'lux')
    await mkdir(project, { recursive: true })
    await mkdir(local, { recursive: true })
    await writeFile(join(project, 'enabled'), '')
    const watcher = t.mock.method(fs, 'watch')
    syncBuiltinESMExports()
    t.after(() => {
      watcher.mock.restore()
      syncBuiltinESMExports()
    })
    let revoked = false
    const close = monitor(root, (): void => {
      revoked = true
    })
    t.after(close)
    const latest = (path: string) =>
      watcher.mock.calls.findLast((call) => call.arguments[0] === path)?.result
    const old = latest(local)
    const sibling = latest(project)
    assert.ok(old && sibling)
    // A dead inotify watch and a replacement with the same sampled metadata.
    if (!live) {
      old.close()
    }
    const original = t.mock.method(old, 'close')
    latest(parent)?.emit('change', 'rename', 'local')
    latest(parent)?.emit('change', 'rename', 'local')
    const fresh = latest(local)
    assert.ok(fresh && fresh !== old)
    assert.equal(latest(project), sibling)
    assert.equal(revoked, false)
    if (live) {
      // Closing before the next native event discards the pending notification.
      assert.equal(original.mock.callCount(), 0)
      old.emit('change', 'rename', 'disabled')
    } else {
      fresh.emit('change', 'rename', 'disabled')
    }
    assert.equal(revoked, true)
    assert.equal(original.mock.callCount(), 1)
  })
}

for (const first of ['parent', 'child']) {
  test(`a deleted policy directory cannot hide a queued opt-out (${first} first)`, async (t) => {
    const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
    t.after(() => rm(root, { recursive: true, force: true }))
    const parent = join(root, '.punt-labs/local')
    const local = join(parent, 'lux')
    await mkdir(join(root, '.punt-labs/lux'), { recursive: true })
    await mkdir(local, { recursive: true })
    await writeFile(join(root, '.punt-labs/lux/enabled'), '')
    const watcher = t.mock.method(fs, 'watch')
    syncBuiltinESMExports()
    t.after(() => {
      watcher.mock.restore()
      syncBuiltinESMExports()
    })
    let revocations = 0
    const close = monitor(root, (): void => {
      revocations++
    })
    t.after(close)
    const parentWatch = watcher.mock.calls.find((call) => call.arguments[0] === parent)?.result
    const childWatch = watcher.mock.calls.find((call) => call.arguments[0] === local)?.result
    assert.ok(parentWatch && childWatch)
    // Complete the change before dispatching either native event.
    fs.writeFileSync(join(local, 'disabled'), '')
    fs.rmSync(local, { recursive: true })
    if (first === 'parent') {
      parentWatch.emit('change', 'rename', 'lux')
    } else {
      childWatch.emit('change', 'rename', 'disabled')
    }
    assert.equal(revocations, 1)
    assert.equal(await active(root), true)
  })
}

test('replacing a policy directory retires the old lease, not its successor', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  const parent = join(root, '.punt-labs')
  const local = join(parent, 'local/lux')
  const backup = join(parent, 'backup')
  await mkdir(join(parent, 'lux'), { recursive: true })
  await mkdir(local, { recursive: true })
  await writeFile(join(parent, 'lux/enabled'), '')
  const watcher = t.mock.method(fs, 'watch')
  syncBuiltinESMExports()
  t.after(() => {
    watcher.mock.restore()
    syncBuiltinESMExports()
  })
  let revoked = false
  const close = monitor(root, (): void => {
    revoked = true
  })
  t.after(close)
  const original = watcher.mock.calls.find((call) => call.arguments[0] === local)?.result
  assert.ok(original)
  await rename(local, backup)
  await mkdir(local)
  watcher.mock.calls
    .find((call) => call.arguments[0] === join(parent, 'local'))
    ?.result?.emit('change', 'rename', 'lux')
  assert.equal(revoked, true, 'retire the old lease before the backup receives any write')
  let replacementRevoked = false
  t.after(
    monitor(root, (): void => {
      replacementRevoked = true
    }),
  )
  await writeFile(join(backup, 'disabled'), '')
  original.emit('change', 'rename', 'disabled')
  assert.equal(await active(root), true)
  assert.equal(replacementRevoked, false)
})

test('a delayed notification for the original enable marker is not a revocation', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  const project = join(root, '.punt-labs/lux')
  await mkdir(project, { recursive: true })
  await writeFile(join(project, 'enabled'), '')
  const watcher = t.mock.method(fs, 'watch')
  syncBuiltinESMExports()
  t.after(() => {
    watcher.mock.restore()
    syncBuiltinESMExports()
  })
  let revocations = 0
  const close = monitor(root, (): void => {
    revocations++
  })
  t.after(close)
  const projectWatch = watcher.mock.calls.find((call) => call.arguments[0] === project)?.result
  assert.ok(projectWatch)
  projectWatch.emit('change', 'rename', 'enabled')
  await delay(50)
  assert.equal(revocations, 0)
  await rm(join(project, 'enabled'))
  projectWatch.emit('change', 'rename', 'enabled')
  assert.equal(revocations, 1)
  projectWatch.emit('change', 'rename', 'opt-out')
  assert.equal(revocations, 1)
})

test('invalid directories fail closed at startup and when discovered later', async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'lux-policy-')))
  t.after(() => rm(root, { recursive: true, force: true }))
  const local = join(root, '.punt-labs/local')
  await mkdir(join(root, '.punt-labs/lux'), { recursive: true })
  await writeFile(join(root, '.punt-labs/lux/enabled'), '')
  await writeFile(local, 'not a directory')
  assert.throws(() => monitor(root, assert.fail), /Cannot monitor/)
  await rm(local)
  const watcher = t.mock.method(fs, 'watch')
  syncBuiltinESMExports()
  t.after(() => {
    watcher.mock.restore()
    syncBuiltinESMExports()
  })
  for (const reported of [false, true]) {
    let revoked = false
    const close = monitor(root, (): void => {
      revoked = true
    })
    t.after(close)
    const parent = watcher.mock.calls.findLast(
      (call) => call.arguments[0] === join(root, '.punt-labs'),
    )?.result
    assert.ok(parent)
    if (!reported) {
      parent.removeAllListeners('change')
    }
    await writeFile(local, 'not a directory')
    if (reported) {
      parent.emit('change', 'rename', 'local')
    } else {
      await delay(750)
    }
    assert.equal(revoked, true)
    await rm(local)
    close()
  }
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
