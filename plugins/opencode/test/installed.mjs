import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { withHost } from './host/open-code.mjs'

const repo = resolve(import.meta.dirname, '../../..')
const artifacts = join(repo, '.tmp/opencode')
mkdirSync(artifacts, { recursive: true })
const home = mkdtempSync(join(artifacts, 'private-'))
const state = join(home, 'stack.json')
function demo(...args) {
  return execFileSync(join(repo, '.venv/bin/python'), ['-m', 'tools.demo_stack', '--state', state, ...args],
    { cwd: repo, env: { HOME: home, PATH: process.env.PATH }, encoding: 'utf8', timeout: 45000 })
}

const scene = { scene_id: 'report' }
const topic = 'form.submit.probe'
function form(owner) {
  return { ...scene, frame_id: 'review', frame_title: `${owner} review`,
    elements: [
      { kind: 'text', id: 'status', content: `${owner} pending` },
      { kind: 'button', id: 'submit', label: `Submit ${owner}`,
        publish: { topic, payload: { owner } } },
    ] }
}

async function raw({ session, version }) {
  const [a, b] = await Promise.all(['Alpha', 'Beta'].map(name => session(name)))
  assert.notEqual(a.id, b.id)
  await Promise.all([a, b].map(async s => assert.match(await s.call('topic_subscribe', { topic }), /subscribed:/)))
  assert.match(await a.call('scene_show', form('Alpha')), /shown:report/)
  assert.match(await b.call('scene_show', form('Beta')), /shown:report/)
  const tree = await a.call('scene_inspect', { ...scene, want_geometry: true })
  assert.match(tree, /Beta pending/)
  const { rect } = JSON.parse(tree).geometry.elements.submit
  demo('screenshot', join(artifacts, 'raw.png'))
  demo('click', Math.round(rect.x + rect.width / 2), Math.round(rect.y + rect.height / 2), '--expect-event')
  assert.match(await a.call('topic_recv', { timeout_seconds: 2 }), /Beta/)
  assert.match(await b.call('topic_recv'), /none/)
  console.log(`${version} raw HTTP: Alpha inspected Beta's form and took Beta's click; Beta received none`)
}

try {
  demo('start')
  try {
    const { hub_port } = JSON.parse(readFileSync(state, 'utf8'))
    const url = `http://127.0.0.1:${hub_port}/mcp`
    await withHost({ root: join(home, 'raw'), url, direct: true }, raw)
  } finally {
    demo('stop')
  }
} finally {
  rmSync(home, { recursive: true, force: true })
}
