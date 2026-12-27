import assert from 'node:assert/strict'
import test from 'node:test'
import { isAbsolute } from 'node:path'
import { executable, trusted } from '../scripts/executable.ts'

test('build tools ignore relative and package-local search paths', () => {
  assert.throws(
    () => executable('git', '.:node_modules/.bin:/tmp/node_modules/.bin'),
    /Cannot find/,
  )
  assert.ok(isAbsolute(executable('git')))
  assert.ok(isAbsolute(executable('npm')))
})

const mac = { uid: 501, gid: 20, platform: 'darwin' } as const
const linux = { uid: 501, gid: 501, platform: 'linux' } as const

test('a Homebrew directory writable by the macOS admin group is trusted', () => {
  assert.ok(trusted({ uid: 501, gid: 80, mode: 0o775 }, mac))
  assert.ok(trusted({ uid: 0, gid: 80, mode: 0o775 }, mac))
})

test('group 80 is an ordinary group outside macOS', () => {
  assert.ok(!trusted({ uid: 501, gid: 80, mode: 0o775 }, linux))
})

test('a world-writable path is never trusted', () => {
  assert.ok(!trusted({ uid: 501, gid: 80, mode: 0o777 }, mac))
  assert.ok(!trusted({ uid: 501, gid: 501, mode: 0o757 }, linux))
})

test('a path writable by another shared group is not trusted', () => {
  assert.ok(!trusted({ uid: 501, gid: 12, mode: 0o775 }, mac))
  assert.ok(!trusted({ uid: 0, gid: 20, mode: 0o775 }, mac))
  assert.ok(!trusted({ uid: 0, gid: 100, mode: 0o775 }, linux))
})

test('another user owning the path is not trusted', () => {
  assert.ok(!trusted({ uid: 502, gid: 80, mode: 0o755 }, mac))
})

test('the caller, their own group and root-owned read-only paths stay trusted', () => {
  assert.ok(trusted({ uid: 501, gid: 501, mode: 0o775 }, linux))
  assert.ok(trusted({ uid: 0, gid: 0, mode: 0o755 }, linux))
})
