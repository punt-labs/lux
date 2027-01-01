# Inbox readiness: protocol and verification

An MCP session offers `lux.mcp-inbox.notify` followed by `lux.mcp-inbox`
on the existing `/ws` listen connection. The Hub selects the former if
supported. Older Hubs select the latter and send no notices. An ordinary
WebSocket listener keeps its push writer. The Display protocol is unchanged.

The first frame is still `ready`. A notice has exactly three fields:

```json
{"kind":"inbox","revision":1,"pending":true}
```

`pending` describes queued work at the instant the writer sampled it. A
parked receive that already holds an event owns it. Cancelling that receive
can put the event back and signal readiness. Draining the queue clears the
flag. A burst uses one queued writer token per socket; revisions can skip.
The sequence starts over with a new socket. Drop older or duplicate revisions.
Within the same live lease, a replacement connection samples the backlog.
When the user enables wake, the listener sends a `renew` with a positive
`checkpoint` request number. Only the negotiated notice socket replies
with `kind: checkpoint`, the matching `id`, and the current `revision`.
The Hub samples that revision under the queue lock without consuming an
event. Only higher revisions may start a turn. Input already waiting at
this boundary stays queued. If the queue was nonempty, the first new
publication starts a fresh revision even if the backlog remains. A partial
drain alone cannot start a turn. A timeout leaves
wake off. An ordinary `renew` still has no reply.
After expiry, re-subscribe and recreate menus. A new OpenCode generation
starts with a new identity and cannot recover an earlier generation's input.

The signal is advisory. A host should recheck its active session before
displaying it. Do not acknowledge input on the basis of a notice. Only an
authorized `topic_recv` takes the event. Validate the topic and the current
form or scene identity. A missed notification can be recovered by reconnecting
within the lease or by an explicit check. No automatic turn is authorized.

## Test partitions

Run `scripts/models/verify_inbox_notices.sh` with `fuzz` and ProB. The bounded model
uses two nonempty intervals, one competing peer, and a socket replacement.
It abstracts the queue to an availability flag; `topic_recv_wait.tex` covers
ordering, handoff and cancellation. The check explores all reachable states,
requires coverage of every operation and checks safety and deadlocks.
The duplicate, stale, wrong-owner and lost-handoff variants must all fail.
The model makes no guarantee of eventual delivery on a broken transport.

| Case | Executable evidence |
| --- | --- |
| Subscribe before or after attach, reconnect and fallback | `tests/hub/test_ws_listen.py` |
| Duplicate token, overflow, empty before write, drain and refill | `tests/hub/test_inbox_notice.py` |
| Receive wins, cancellation restores, expiry, displacement | `tests/hub/test_inbox_notice.py` and `tests/hub/test_inbox_queue.py` |
| Extra click and stale form topic | `tests/operations/test_form_submit_topics.py` |
| Repeated revisions, invalid payload, close | `plugins/opencode/test/notices.test.ts` |
| Two conversations and one private event | `plugins/opencode/test/native.mjs` |
| Submit, tree selection, Markdown link, menu item | `plugins/opencode/test/host/readiness.mjs` through `npm run test:installed` |
| Terminal visibility, manual receive and cancellation | `npm run test:policy` in `plugins/opencode` |
