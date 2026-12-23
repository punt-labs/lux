// Submit real permission replies through the private OpenCode API.
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { endpoint } from '../src/hub.ts'
import { withHost } from './host/open-code.mjs'

const url = endpoint()
assert.ok(url.port && url.port !== '8430', 'Use a private demo Hub')
const root = await mkdtemp('/tmp/lux-approval-')
try {
  await withHost(
    { root, plugin: fileURLToPath(new URL('../', import.meta.url)), url: url.href, direct: true },
    async ({ session, client }) => {
      for (const message of [undefined, 'Use a private stack']) {
        const s = await session('Permission check', 'ask')
        // Start the turn first: the permission request only exists while ping is blocked.
        const result = s
          .call('ping')
          .catch(
            /** @param {unknown} error */ (error) =>
              error instanceof Error ? error.message : String(error),
          )
        const signal = AbortSignal.timeout(10000)
        let request
        while (!request) {
          request = (await client.permission.list({ sessionID: s.id }, { signal })).find(
            (p) => p.action === 'lux',
          )
          if (!request) {
            await delay(50, undefined, { signal })
          }
        }
        await client.permission.reply({
          sessionID: s.id,
          requestID: request.id,
          decision: 'reject',
          message,
        })
        const text = await result
        if (message) {
          assert.ok(text.includes(message), text)
        } else {
          assert.match(text, /^No ping result in Permission check's transcript/)
        }
        console.log(
          message ? 'Feedback reached the requesting model' : 'Plain rejection stopped the turn',
        )
      }
    },
  )
} finally {
  await rm(root, { recursive: true, force: true })
}
