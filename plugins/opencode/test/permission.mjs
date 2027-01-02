// Submit real permission replies through the private OpenCode API.
import assert from 'node:assert/strict'
import { mkdtemp, rm, writeFile, unlink } from 'node:fs/promises'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { endpoint } from '../src/hub.ts'
import { Lux } from '../src/rpc.ts'
import { withHost } from './host/open-code.mjs'
import { origin, start, stop } from './host/room.mjs'

const plugin = process.env.LUX_TEST_PLUGIN ?? fileURLToPath(new URL('../', import.meta.url))
const root = await mkdtemp('/tmp/lux-approval-')
const state = join(root, 'stack.json')
const url = endpoint(start(state).url)
assert.ok(url.port && url.port !== '8430', 'Use a private demo Hub')
try {
  await withHost(
    { root, plugin, url: url.href, direct: true },
    async ({ session, client, location, expectWake, markers }) => {
      const owner = await session('User enabled wake', 'ask')
      const sessionID = owner.id
      // Only the test publisher is pre-authorized. The five delivery permissions remain ask.
      await client.session.update({
        sessionID,
        permissions: [
          { action: 'lux', resource: '*', effect: 'ask' },
          { action: 'lux', resource: 'topic_publish', effect: 'allow' },
        ],
      })
      const topic = 'test.permission.wake'
      const rpc = client.rpc(Lux)
      const turns = async () =>
        (await client.message.list({ sessionID })).data.filter(
          (m) => m.type === 'synthetic' && JSON.stringify(m).includes('Lux input is waiting'),
        ).length
      const noPrompt = async () =>
        assert.deepEqual(
          (await client.permission.list({ sessionID })).map((p) => p.resources),
          [],
          'A wake operation prompted',
        )
      /** @param {boolean} enabled */
      const wake = async (enabled) => {
        const signal = AbortSignal.timeout(8000)
        let done = false
        const request = rpc.wake({ sessionID, enabled }, { location, signal }).finally(() => {
          done = true
        })
        const watch = async () => {
          for (let attempt = 0; attempt < 200; attempt++) {
            if (done) {
              return
            }
            await noPrompt()
            await delay(40, undefined, { signal })
          }
        }
        const [result] = await Promise.all([request, watch()])
        return result
      }
      assert.equal((await wake(true)).enabled, true)
      assert.match(await owner.call('topic_subscribe', { topic }), /subscribed/)
      for (const count of [1, 2]) {
        const signal = AbortSignal.timeout(15000)
        if (count === 2) {
          await client.location.reload()
          while (
            !(await client.mcp.list({ location })).data.some(
              (s) => s.name === 'lux' && s.status.status === 'connected',
            )
          ) {
            await delay(80, undefined, { signal })
          }
          assert.equal(
            (await rpc.connect({ sessionID, origin, automatic: true }, { location, signal })).wake,
            true,
          )
        }
        const resumed = expectWake(topic, '')
        const publish = await rpc.run(
          { sessionID, action: { verb: 'topic-publish', input: `${topic} {"count":${count}}` } },
          { location, signal },
        )
        assert.equal(publish.error, false, publish.text)
        while (!resumed.results.length && !signal.aborted) {
          await noPrompt()
          await delay(50)
        }
        assert.ok(resumed.results.length, `Wake ${count} did not receive the published event`)
        await client.experimental.session.wait({ sessionID }, { signal })
        assert.equal(await turns(), count)
        assert.match(resumed.results[0] ?? '', /event:test\.permission\.wake/)
        assert.equal(await owner.call('topic_recv'), 'none')
        await noPrompt()
      }
      assert.equal((await wake(false)).enabled, false)
      assert.equal(await owner.call('topic_publish', { topic }), 'delivered:1')
      await delay(700)
      assert.equal(await turns(), 2)
      await noPrompt()
      const offSignal = AbortSignal.timeout(7000)
      const ping = rpc.run({ sessionID, action: { verb: 'ping' } }, { location, signal: offSignal })
      let prompt
      while (!prompt) {
        prompt = (await client.permission.list({ sessionID }, { signal: offSignal })).find(
          (p) => p.action === 'lux' && p.resources.includes('ping'),
        )
        if (!prompt) {
          await delay(40, undefined, { signal: offSignal })
        }
      }
      await client.permission.reply({ sessionID, requestID: prompt.id, decision: 'once' })
      assert.equal((await ping).error, false)
      await client.session.update({
        sessionID,
        permissions: [
          { action: 'lux', resource: '*', effect: 'ask' },
          { action: 'lux', resource: 'wake', effect: 'deny' },
        ],
      })
      const blocked = await wake(true)
      assert.equal(blocked.enabled, false)
      console.log('Explicit wake denial:', blocked.error)
      assert.equal((await rpc.sidebar({ sessionID }, { location })).delivery, 'denied')
      assert.equal((await wake(false)).enabled, false)
      const disabled = join(markers, 'disabled')
      await writeFile(disabled, '')
      try {
        assert.equal((await wake(true)).enabled, false)
        assert.equal((await rpc.sidebar({ sessionID }, { location })).status, 'disabled')
        await wake(false)
      } finally {
        await unlink(disabled)
      }
      console.log(
        'Wake under ask delivered once before and after reload; off stopped turns and explicit denial remained visible',
      )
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
      const asking = await session('Screenshot under an ask rule', 'ask')
      const shot = asking.call('display_screenshot')
      const finished = shot.then(
        () => true,
        () => true,
      )
      // An unanswered prompt would hold the turn, so report it instead of timing out.
      const watch = async () => {
        do {
          const waiting = await client.permission.list({ sessionID: asking.id })
          assert.deepEqual(waiting, [], 'OpenCode asked before a screenshot')
        } while (!(await Promise.race([finished, delay(20, false)])))
      }
      const [taken] = await Promise.all([shot, watch()])
      assert.match(taken, /Lux, \d+ x \d+/)
      console.log('Screenshot returned without a prompt under an ask rule')
      const denied = await session('Screenshot under a deny rule', 'deny')
      const refusal = await denied.call('display_screenshot')
      assert.doesNotMatch(refusal, /Lux, \d+ x \d+/)
      assert.match(refusal, /denied/i)
      console.log('Deny rule blocked the screenshot:', refusal)
    },
  )
} finally {
  stop(state)
  await rm(root, { recursive: true, force: true })
}
