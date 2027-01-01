import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { lstatSync, readFileSync, realpathSync } from 'node:fs'
import { createConnection } from 'node:net'
import { tmpdir } from 'node:os'
import { basename, join, resolve } from 'node:path'
import { z } from 'zod'
import { roster } from '../probe-data.mjs'

// tests.placed_terminal.ORIGIN. Only the TUI supplies this to the server.
export const origin = { terminal: '0a1b2c3d.7', pane: '' }
export const headers = { 'X-Lux-Origin-Terminal': origin.terminal }
const repo = resolve(import.meta.dirname, '../../../..')
const stack = z.object({
  root: z.string().refine((root) => {
    // StackLauncher creates a private directory with mkdtemp. Reject links,
    // traversal and shared directories before using any path from the state.
    if (resolve(root) !== root || !/^lux-demo-[\w-]+$/.test(basename(root))) {
      return false
    }
    const info = lstatSync(root)
    return (
      info.isDirectory() &&
      info.uid === process.getuid?.() &&
      (info.mode & 0o077) === 0 &&
      realpathSync(root) === join(realpathSync(tmpdir()), basename(root))
    )
  }),
  display: z.string().min(1),
  hub_port: z.int().positive().max(65535),
})

/** @param {string} state */
export function start(state) {
  execFileSync(join(repo, '.venv/bin/python'), ['-m', 'tests.opencode_terminal', state], {
    cwd: repo,
    env: {
      HOME: resolve(state, '..'),
      PATH: process.env.PATH,
      DEMO_OWNED_FRAME_GRACE_SECONDS: '1',
    },
    timeout: 180000,
  })
  return load(state)
}

/** @param {string} state */
export function load(state) {
  const data = stack.parse(JSON.parse(readFileSync(state, 'utf8')))
  return { ...data, url: `http://127.0.0.1:${data.hub_port}/mcp` }
}

/** @param {string} state */
export function stop(state) {
  execFileSync(
    join(repo, '.venv/bin/python'),
    ['-m', 'tools.demo_stack', '--state', state, 'stop'],
    {
      cwd: repo,
      env: { HOME: resolve(state, '..'), PATH: process.env.PATH },
      timeout: 45000,
    },
  )
}

/** @param {string} root */
export async function observe(root) {
  const socket = createConnection(join(root, 'run/observer.sock'))
  socket.setTimeout(5000, () => socket.destroy(Error('Hub observer timed out')))
  let text = ''
  for await (const chunk of socket.setEncoding('utf8')) {
    text += String(chunk)
  }
  const result = z
    .object({ roster, menus: z.object({ menus: z.array(z.json()) }) })
    .parse(JSON.parse(text))
  assert.ok(result.roster.clients.length)
  return { clients: result.roster.clients, menus: JSON.stringify(result.menus) }
}
