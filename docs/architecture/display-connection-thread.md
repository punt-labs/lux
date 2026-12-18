# Display connection thread: connection management apart from rendering

Status: design, awaiting operator ratification. Mission m-2026-12-18-002.
The ADR text is in section 9; it is not yet in `DESIGN.md`.

## 1. Problem

The Display serves its Unix socket only inside the render thread, once per
painted frame. `hello_imgui` idles a hidden or unchanging window to about
1 frame a second (`display_info` reported `fps 1.0` on the operator's real
Display). The Hub's waits are 1 s each: the dial handshake, the liveness
ping (`CONNECTION_TIMING.ping_timeout`, `kernel/connection_timing.py`), and
`GRACE_CONNECT_SECONDS` in `hub/late_display_grace.py`. After a Hub restart
the Hub dials, gets no `ReadyMessage` inside 1 s, drops the dial, and redials
every second for 60 s. Each redial is abandoned before the Display reads it
(`lux.log`: `client_sender: send failed (BrokenPipeError); dropped
ReadyMessage`, once a second). `lux display restart` then reports "did not
come back within 30s". The Xvfb demo stack paints 25 fps and cannot
reproduce this.

Reading the code shows two further effects of the same cause. Both are read
from source, not measured.

- `SocketListener.accept_connections` accepts **one** connection per frame.
  At 1 fps, N queued dials take N seconds to accept.
- `ClientReader.read` takes **one** 64 KiB `recv` per readable socket per
  frame (`_RECV_CHUNK`). At 1 fps a 1 MiB scene takes about 16 s to arrive.

Operator ruling: separate connection management from rendering. Connection
management runs on its own thread and answers at once, whatever the frame
rate. The render thread paints and consumes what connections deliver. The
Hub's timeouts are not raised. No z-spec model check is run for this change
(operator ruling, 2026-12-17); the threading is proven by tests (section 7).

## 2. What the render thread does today besides painting

One frame, from `RenderLoop.run` (`display/render_loop.py`):
`FrameTurn.run(TerminalActivity.pump, _render_scene, _flush_events)`, then
the GL swap, then `FrameTurn.after_swap`.

"Side" is where the duty belongs after this change: **conn** is the new
connection thread, **render** stays on the render thread, **worker** is a
small helper thread, **render (GL)** is render because it needs the GL
context.

| # | Duty | Where it runs today | Cost to the frame | Side |
|---|------|---------------------|-------------------|------|
| 1 | Accept `AF_UNIX` dials | `FrameTurn.run` then `SocketListener.accept_connections`: `select(0)` and one `accept` per frame | Cheap, but one dial per frame | conn |
| 2 | Handshake: send `ReadyMessage` | `SocketListener._admit` then `ClientSender.reply_to_client`; send waits up to the frame deadline (0.1 s) or a 1 s one-off budget | Can block the frame on a slow peer | conn |
| 3 | Cross-host TLS accept and handshake pump | `FrameTurn.pump_cross_host`: `CrossHostListener.accept_pending` once per frame, `pump_ready`, then `SocketListener.promote_connection` | One non-blocking `do_handshake` step per pending peer per frame; self-bounding relies on the per-frame cadence (DES-090 W10) | conn |
| 4 | Read inbound frames and decode JSON | `SocketListener.poll_clients` then `ClientReader.read` then `_dispatch`: `reader.drain_typed(CLIENT_VOCABULARY)` | One 64 KiB `recv` per socket per frame; JSON decode of a whole scene runs in the frame | conn |
| 5 | Identify the peer | `RenderLoop._handle_connect` then `HubReconciliation.handle_connect` and `_identify`: T6 and Gate 2 checks, `_preempt_stale_hub`, `register_client_identity` | Cheap; mutates the client registry | conn |
| 6 | Reject content from an unidentified or non-hub fd | `IdentityGuard.reject_scene_unless_hub`, `reject_if_unidentified` (called from `RenderLoop._handle_scene`, `ContentMessageGate.*`) | Cheap; reads the client registry | conn |
| 7 | Pong | `RenderLoop._handle_message` then `ClientQueries.handle` (`PingMessage`) then `reply_to_client` | Cheap, but late: waits for the next frame | conn |
| 8 | Queries that need no render state: `list_clients`, `list_errors`, `list_recent_events`, unknown kinds | `ClientQueries._query` then `QueryRouter.handle_query`; handlers `SocketListener.client_report`, `DisplayLog.report` | Cheap | conn |
| 9 | Queries that read replica or ImGui state: `list_scenes`, `inspect_scene`, `display_state`, `get_display_info` (`hello_imgui.get_runner_params`), `get_window_settings`, `get_theme`, `set_frame_state`, `frame_perf`, introspect, list-scenes | `ClientQueries._introspect`, `_list_scenes`, `_query`; `SceneReports`, `SceneInspector`, `WindowSettings`, `FrameCommands` | Cheap; but they read state the render thread mutates | render, answered through the outbox |
| 10 | Install a scene | `RenderLoop._handle_scene`: `ImGuiRendererFactory.receive` (bind factory, wrap handlers, plot audit), `SceneReplica.handle_framed_scene`, `ClientSender.hold_ack` | Proportional to scene size | render |
| 11 | Install menus and theme | `ContentMessageGate.handle_agent_menus`, `handle_callback_menus`, `handle_theme` (`hello_imgui.apply_theme`) | Cheap | render |
| 12 | Manifest purge | `HubReconciliation.handle_manifest` then `scenes.departure.sweep.run` | Proportional to scenes held | render |
| 13 | Release acks after the swap | `FrameTurn.after_swap` then `ClientSender.release_acks`, under a 0.1 s send budget | Blocks the render thread on a slow peer, up to 0.1 s | render decides, conn sends |
| 14 | Deliver interactions to the Hub | `RenderLoop._flush_events` then `InteractionDelivery.deliver` then `ClientSender.send_to_client`, under the 0.1 s frame deadline | Blocks the render thread on a slow peer | render queues, conn sends |
| 15 | Disconnect cleanup | `SocketListener.remove_client` then `RenderLoop._on_client_disconnected` (`reassign_scenes_of`, `MenuReplica.forget_hub`, `AddressRendering.forget_connection`) | Cheap | split: registry on conn, replica on render |
| 16 | Terminal daemon connection | `TerminalActivity.pump` then `RemoteSessions.pump_frame` then `RemoteSessionPool.pump(0.006)`; `_ensure_connection` then `RedialPolicy.dial` then `TerminalConnection` (non-blocking `connect_ex`); `_receive` feeds `RemoteSession.receive`; keystrokes via `send` and `queue` | Up to 6 ms of every frame (`pump_frame`); the default `pump` budget is 3 ms. Also sets `fps_idling.enable_idling` | conn (I/O); sessions' screen state stays render |
| 17 | Image decode and texture upload | `TextureCache.get_or_load`, `get_or_load_data`, `_create_texture*`, `_open_capped` (PIL `open` and `convert("RGBA")`, up to the 8K cap), called from the image renderer during paint | A large image stalls one frame by tens to hundreds of ms | worker for decode; GL upload stays render (GL) |
| 18 | Screenshot read | `ScreenshotQueue.before_swap` then `FramebufferCapture.read_frame` | Needs GL_BACK before the swap | render (GL) |
| 19 | Screenshot PNG encode and write | `ScreenshotQueue.after_swap` then `_save`: `mkdir`, `mkstemp`, `image.save(PNG)` | Encode of a full-window frame right after the swap | worker, reply through the outbox |
| 20 | Window placement persistence | `WindowGeometryKeeper.remember_frame` (`post_new_frame`): reads GLFW each frame, writes a small JSON file once the window settles | A tiny read per frame; a tiny write on settle | render |
| 21 | Error and event recording | `DisplayLog.record_error`, `record_event`, already under a lock (the browser-open thread already reports into it) | Cheap | shared, already locked |
| 22 | Link opening | `BrowserOpener.open` already runs on its own thread | None | worker (existing precedent) |
| 23 | Scene receipt timing | `FrameTurn.scene_received` called from `_handle_scene` | Cheap | render (at install) |
| 24 | Fonts, `DisplaySetup`, `WindowSettings.start` | `_on_post_init`, `DisplaySetup.parameters` | One-time at start | render |

Findings that were not on the brief: items 1 and 4 (one accept and one
64 KiB read per frame), 6, 13 and 14 (the render thread blocks inside socket
sends, up to 0.1 s each), 16 (the terminal pump spends up to 6 ms of every
frame), and 17 and 19 (image decode and PNG encode run in the frame).

Items 17 and 19 do not starve connections once the connection thread exists;
they only cost frames. Section 8 asks whether to bundle them.

## 3. Proposed split

### 3.1 Ownership

**Connection thread** (`ConnectionThread`, in a new package
`display/connection/`) is the only thread that reads or writes a client
socket. It owns, and only it touches:

- the listening `AF_UNIX` socket and the opt-in cross-host listener
  (`CrossHostListener`);
- every client socket, its `FrameReader`, and `ClientRegistry`
  (names, kinds, `HubId`s, connect times, `fd_to_client`);
- each socket's outgoing byte buffer (section 3.3);
- the want-write set (`WantWriteState`);
- `IdentityGuard` and the identify half of `HubReconciliation`;
- the terminal daemon connection's socket and its buffers (section 3.6).

It never imports `display.replica`, `display.renderers`, `imgui_bundle` or
`OpenGL`. A layer rule in `make check-layers` enforces that (section 7).

**Render thread** keeps everything that needs ImGui, GL, or the replica:
`SceneReplica`, `MenuReplica`, `AddressRendering`, `WidgetStateStore`,
`PendingInteractions`, the ImGui renderer factory, `TextureCache`
(including GL upload), `WindowSettings`, theme, screenshot GL read, window
placement. It never touches a socket.

**Workers** do CPU or file work that neither of those should do: PNG encode
and write (item 19) and, if bundled, image decode (item 17). A worker has no
shared state; it takes a value in and puts a value out.

### 3.2 The handoff: two queues of typed values

Two `queue.SimpleQueue` objects (unbounded; `put` never blocks), each
carrying frozen dataclasses. A value is owned by the thread that holds it:
the sender does not touch it after `put`.

**Inbox, connection to render.** Drained at the top of each frame by
`FrameTurn.run`, in arrival order, before any painting. Contents:

| Value | Contents | Replaces |
|-------|----------|----------|
| `SceneArrived` | `fd`, `hub: HubId`, decoded `SceneMessage` | `RenderLoop._handle_scene` entry |
| `MenusArrived`, `CallbackMenusArrived`, `ThemeArrived` | `hub`, the message | `ContentMessageGate.*` entry |
| `ManifestArrived` | `hub`, scene ids, `live_hubs: frozenset[HubId]` computed on conn | `HubReconciliation.handle_manifest` entry |
| `ClientIdentified` | `fd`, `hub` | `RenderLoop._handle_connect` tail (`AddressRendering.note_connection`) |
| `ClientDeparted` | `fd`, `hub` resolved before the registry forgot it | `RenderLoop._on_client_disconnected` |
| `QueryAsked` | `fd`, the request (introspect, list-scenes, generic query that needs render state) | `ClientQueries._query` entry |
| `DeliveryReport` | which interactions reached a Hub, which were dropped | the return value of `InteractionDelivery.deliver` |
| `TerminalFrames` | decoded daemon frames for the replicas | `RemoteSessionPool.pump` receive loop |

Identity checks (items 5 and 6) happen on conn before posting, so the
render thread only ever sees content from an identified fd, with its `HubId`
already resolved. That keeps DES-090 Invariant 1 (verify, then identify, then
content) unchanged and in one thread.

**Outbox, render to connection.** Drained by the connection thread on every
loop pass. Contents:

| Value | Contents | Replaces |
|-------|----------|----------|
| `Reply` | `fd`, a reply message (query response, introspect response) | `ClientSender.reply_to_client` from query handlers |
| `AckBatch` | `(fd, scene_id)` pairs, in install order | `ClientSender.release_acks` |
| `Interaction` | `hub_token`, the `RemoteEventHandlerInvocation` | `ClientSender.send_to_client` |
| `TerminalSend` | a daemon frame (keystrokes, attach, close) | `RemoteSessionPool.send` |
| `Stop` | none | shutdown |

Ownership of mutable state is never shared: the render thread holds the held
acks and the pending-interaction buffer, the connection thread holds the
registry and the socket buffers.

### 3.3 One writer per socket

Only the connection thread writes a client socket, and it never blocks on a
peer. Each socket has an outgoing byte buffer (the pattern
`terminal/connection.py` already uses: `SocketWriter(limit=...)`). A reply is
appended to the buffer with a deadline of 1 s from the append; the loop
watches the socket for writability and flushes. A buffer that cannot start
draining by its deadline, or that exceeds its cap, severs that client. That
keeps today's rule: a reply the client misses ends its connection, because
the Hub matches replies by order (DES-102).

This removes `set_frame_deadline`, `clear_frame_deadline`, `_FRAME_SEND_BUDGET`
and `_SWAP_SEND_BUDGET`. A stuck peer can no longer stall the render thread
or any other peer.

### 3.4 What answers at once, and what waits

Answered by the connection thread immediately, from its own state:
`ReadyMessage` on accept; `PongMessage` for a ping; `list_clients`,
`list_errors`, `list_recent_events` and unknown message kinds; the identify
handshake; every protocol-level refusal (T6, Gate 2, unidentified content).

A pong says the Display is reading and alive. It does not say a frame was
painted. DES-102 already treats a pong that way ("a pong would say only that
the display is reading"), so the Hub's keepalive and dial handshake need no
change.

Must wait for the render thread, and why:

- **Scene ack.** DES-102: "an ack means a frame survived the scene. The
  display installs a scene on receipt but holds its ack. It sends every held
  ack, in receipt order, after the next completed buffer swap." The render
  thread installs arrivals at the top of frame N, holds `(fd, scene_id)`, and
  posts one `AckBatch` from `FrameTurn.after_swap` once the swap completed.
  The connection thread writes it. A scene that arrives while frame N is
  painting waits in the inbox until frame N+1; it is never installed
  mid-frame. An ack is therefore never sent before a swap that follows the
  scene's install. The `ack_on_receipt` defect that DES-102 records cannot
  reappear.
- **Queries that read replica or ImGui state** (item 9). They are answered
  from the frame after they arrive, through the outbox. Only one query is in
  flight per dial, and the Hub matches a query response by being the one in
  flight, so a response arriving later than a pong cannot be mismatched.
  Acks match by position among acks, pongs by the ping's `ts`
  (`hub/reply_sink.py`), so different kinds may interleave freely; acks stay
  in install order because one thread posts them.
- **Screenshot reply.** Unchanged: read before the swap, encoded by a
  worker, replied after.

### 3.5 Waking the render loop

An idle `hello_imgui` loop sleeps in its event wait for up to `1/fps_idle`.
When the first item lands in an empty inbox, the connection thread calls
`glfwPostEmptyEvent` (thread-safe per GLFW) through `GlfwLibrary`
(`display/glfw_loader.py`, which already resolves the live libglfw handle). A
`wake` callback is injected into `ConnectionThread`, so tests need no GLFW.
Posting only on the empty-to-non-empty edge avoids a wake per message.

The wake is best effort. Correctness never depends on it: if the window is
hidden and the swap itself blocks, the scene is painted and acked late, but
the handshake, pong and every connection duty are unaffected. Assumption to
prove in the first commit, on the demo stack: the empty event wakes the idle
loop; and `immapp.run` releases the GIL while it waits, so a Python thread
runs during `run()` (the existing `BrowserOpener` thread and `DisplayLog`'s
lock suggest it does, but nothing here proves it yet).

### 3.6 Terminal daemon connection

`RemoteSessionPool` keeps its session state (the screen model each terminal
element paints) on the render thread. Its socket, redial policy
(`RedialPolicy`) and `TerminalConnection` move to the connection thread.
Decoded frames arrive as `TerminalFrames`; keystrokes and attach requests
leave as `TerminalSend`. `TerminalActivity.pump` shrinks to draining frames
and setting `enable_idling`, with no I/O. The per-frame 6 ms budget goes
away.

## 4. Locks and shared state

Design rule: **no object is touched by both threads, except the two queues
and `DisplayLog`.** Because ownership is by thread, there is nothing to lock.

| Object | Owner | Other thread's access |
|--------|-------|-----------------------|
| Listening sockets, client sockets, readers, write buffers, `ClientRegistry`, `WantWriteState`, `IdentityGuard`, terminal socket | conn | none |
| `SceneReplica`, `MenuReplica`, `AddressRendering`, `WidgetStateStore`, `PendingInteractions`, held acks, `TextureCache`, `WindowSettings` | render | none |
| Inbox, outbox | queue | `SimpleQueue.put` and `get_nowait` only; the queue's internal lock is never held across a blocking call |
| `DisplayLog` | shared | existing leaf lock (`threading.Lock`); no other lock is taken while it is held |
| Wake flag | shared | one `threading.Event`; set by conn, cleared by render |

No path where either thread blocks on the other:

- Render to conn: `outbox.put` on an unbounded `SimpleQueue` never blocks.
  Nothing in the render thread waits for a reply from conn.
- Conn to render: `inbox.put` never blocks; the wake is `glfwPostEmptyEvent`,
  which returns at once.
- Conn blocks only in `select` (with a timeout and a wake-up socketpair for
  the outbox) and never in a send, section 3.3.
- Render blocks only in GL and the event wait, both outside our code.
- The only lock is `DisplayLog`'s, a leaf lock never held while waiting for
  anything. With one lock and no nesting there is no lock order to violate.
- The bind lock and spawn lock of DES-037 are taken only in `setup()` and at
  exit, both on the main thread with the connection thread not running.

The threads share the GIL. If a native ImGui call runs long on the render
thread, the connection thread waits for that call, so "at once" means within
the longest native call, tens of milliseconds, not within a frame. At 1 fps
frames are cheap, so the fix holds where the defect occurs.

Caveat on JSON decode: scene decode (item 4) runs on the connection thread.
A very large scene delays a pong by its decode time. `MAX_MESSAGE_SIZE`
bounds it. If that proves too slow, decode moves to a worker; nothing in
this design prevents it.

## 5. Shutdown, restart and the singleton lifecycle (DES-037)

- **Bind and liveness unchanged.** `SocketListener.setup` (probe, clean
  stale, bind, listen under the bind lock) runs on the main thread before
  `immapp.run`, as today. The socket is authoritative for liveness (DES-037
  decision 1), so `ACCEPTING` is true from `listen` on and the large backlog
  (128) still covers the window before the thread starts.
- **Start.** The connection thread starts in `RenderLoop._on_post_init`,
  after the GL context exists. `ReadyMessage` therefore still means "a window
  exists", as it does now. Starting at `setup` instead would let `ensure()`
  return before any window exists; open question Q1.
- **Stop.** `RenderLoop._on_exit` calls `connections.stop()`: post `Stop`,
  wake the loop, join with a 3 s bound (the bound `hub/liveness.py` uses). The
  connection thread closes clients, the cross-host listener and the terminal
  socket on its way out. Only after the join does `_on_exit` unlink the
  socket path and remove the pid file, so the path is never unlinked while a
  live thread still accepts on it.
- **Crash of the connection thread.** A non-`ProgrammerError` in one loop pass
  is logged and the pass continues (the same crash boundary
  `FrameTurn.pump_cross_host` has). A `ProgrammerError` (a defect) posts
  `ConnectionsFailed` and the render thread sets the window to close, so a
  Display that cannot hear its Hub exits rather than sitting deaf. The Hub
  then sees a dead socket and its existing respawn and quarantine path
  (DES-085, DES-093) applies.
- **Crash of the render thread** ends the process; the kernel closes every
  socket and the thread dies with it. Unchanged.
- **Restart.** `lux display restart` and Hub restart behave as today, except
  that a hidden Display now serves the new dial within the loop pass, which is
  the fix. A Hub restart no longer depends on the Display's frame rate.
- **Cross-host cadence (DES-090 W10).** `accept_pending` runs once per
  connection-loop pass, not once per frame. The pending set stays bounded by
  `_MAX_PENDING` (64) and the 5 s handshake budget, which are the bounds that
  held the cadence's guarantee; the loop's pass rate is event-driven, so the
  bound does not need a frame clock.

## 6. Alternatives rejected

- **Raise the Hub's timeouts.** Ruled out by the operator. It also only moves
  the failure: a 1 MiB scene still takes 16 s to arrive at 1 fps.
- **Keep one thread, service sockets more often** (for example a timer that
  calls `FrameTurn.run` between frames). ImGui callbacks run only inside the
  frame; there is no place to run between frames without threads.
- **Make the render loop paint faster when hidden.** The throttle belongs to
  the window system; we cannot rely on defeating it.
- **A lock around each socket so both threads write.** The render thread
  would wait on a lock the connection thread holds during a slow send. One
  writer per socket removes the lock and the wait.
- **asyncio on the connection side.** The code is synchronous `select`
  throughout and the handoff is two queues; an event loop adds a second
  concurrency model for no gain.

## 7. Test plan

All tests run with `make test`; none needs a GPU. The proof of "answers at
once" is a stalled render thread, not a lucky timing.

### 7.1 The failing-first test

`tests/display/test_connection_independent_of_frames.py`.

Setup: build the Display's sockets and a render driver that calls the
per-frame entry once per second, imitating `hello_imgui` idling at 1 fps. A
probe client dials, reads `ReadyMessage`, sends `ConnectMessage` then
`PingMessage`, and records the time to `Ready` and to `Pong`.

Assertion: both within 100 ms.

On the existing code the probe's `Ready` arrives up to 1 s after dial (the
next `accept_connections`), so the test fails with a measured latency near
1000 ms. That output is recorded in the commit. After the change the same
probe and assertion pass with the connection thread running; the harness
line that starts the render driver is the only edit. A second case does the
same with 8 queued dials and asserts all 8 get `Ready` inside 100 ms, which
fails today at about 8 s.

### 7.2 Proving the threading

1. **Render stalled.** The render driver blocks on an `Event` for 5 s. The
   probe still gets `Ready`, `Pong` and `list_clients` inside 100 ms, and a
   `SceneMessage` lands in the inbox. This proves the connection thread
   needs nothing from the render thread.
2. **Ack waits for a swap.** Send a scene, assert no `AckMessage` within
   300 ms, drain the inbox, post the after-swap batch, then assert exactly one
   ack arrives, in install order for several scenes. Proves DES-102.
3. **Connection stalled.** Make a peer that never reads, fill its buffer, and
   post replies to it. `FrameTurn.run` still completes within one frame
   budget, `outbox.put` returns at once, and the stuck client is severed at
   its deadline while a second client keeps getting pongs.
4. **Single writer, no interleaving.** The render side posts 1000 replies and
   acks across 8 clients while the connection thread pongs; every client's
   `FrameReader` decodes every frame (no torn bytes) and acks keep install
   order. Run with `sys.setswitchinterval(1e-6)` to force switches.
5. **Thread affinity.** A small `ThreadOwned` guard on `ClientRegistry`,
   `SocketListener`, `SceneReplica` and `PendingInteractions` records the
   owning thread at first use and raises `ProgrammerError` on use from
   another thread. Always on in tests, so any shared use found by the other
   tests is a failure. The guard has a unit test of its own.
6. **Layer rule.** `make check-layers` gets a rule: `display/connection/`
   may not import `display.replica`, `display.renderers`, `imgui_bundle` or
   `OpenGL`, and nothing outside it may import `ClientRegistry` or the
   write buffers. A test asserts the rule is present.
7. **Wake.** The wake callback fires once on the empty-to-non-empty edge and
   not again until the inbox is drained.
8. **Shutdown.** `stop()` returns within the join bound with a client
   mid-send; the socket path is unlinked only after the thread exits; a
   second `RenderLoop` can bind the path immediately (DES-037).
9. **Cross-host.** The existing `CrossHostPump` stand-in test runs against
   the thread; `accept_pending` is called once per pass and a promoted
   socket reaches the content gate unidentified (Invariant 1).
10. **Failure.** A `ProgrammerError` in the loop posts `ConnectionsFailed`
    and ends the window.
11. **Behavior carried over.** The existing `tests/display/test_socket_server.py`
    and `test_frame_turn.py` cases are rewritten against the new owners, not
    deleted: scene routing, identity gates, manifest purge, disconnect
    cleanup, evicted-interaction compensation.

### 7.3 Real entry point

The leader runs the demo stack from this branch, restarts the Hub against a
running Display and confirms the Display's `Ready` and pongs, using
`demo_stack events` and `inspect`, plus a screenshot of a scene sent
afterwards. The Xvfb Display paints 25 fps, so it cannot show the original
defect; the unit tests in 7.1 and 7.2 are the proof of the defect. The
operator's real Display is not a test bed. After the merge the leader runs
`make reload && lux display restart` on it from `main` and reads `lux.log`
for a clean first dial.

### 7.4 Commit order

1. The failing 7.1 test and the GIL and wake assumption checks.
2. `ConnectionThread`, the two queues, one writer per socket, and moving
   accept, `Ready`, read, identify, pong and the `conn`-side queries;
   `RenderLoop` consumes the inbox. Scene, menu, theme, manifest, acks and
   interactions go through the queues in this commit, because the single
   writer rule needs them.
3. The terminal daemon connection (section 3.6).
4. The screenshot encode worker (item 19).
5. ADR text appended to `DESIGN.md`, `system.tex` updated, and the docs the
   change makes false corrected (`docs/architecture/display-server.tex`,
   `CLAUDE.md` module table).

## 8. Open questions for the operator

Each has a recommendation first.

**Q1. When does the connection thread start?** Recommend `post_init`, so
`ReadyMessage` still means "a window exists" and `ensure()` keeps its
meaning. The alternative is to start at `setup`, which also removes the
macOS cold-start stall (`LateDisplayGrace`, about 50 s on a notification
storm) from the Hub's view, at the price that the Hub may push scenes to a
Display with no window yet.

**Q2. A hidden window may still ack a scene late.** The Hub's isolation
probe waits 1.0 s for each scene's ack (`_PROBE_TIMEOUT_SECONDS` in
`hub/batch_sender.py`) and drops the dial as unresponsive if none comes. The
ack still has to follow a completed swap (DES-102), so a Display that cannot
swap faster than 1 fps can still miss it. Recommend: wake the loop on arrival
(section 3.5), measure on the real Display after merge, and only if a hidden
window still swaps slowly bring a Hub-side ruling (for example, a pong with
an ack pending counts as late rather than unresponsive). That would be a
DES-102 amendment, not a timeout raise. Isolation mode runs only after a
suspected crasher, so this is not on the normal restart path.

**Q3. Is the terminal daemon connection in this change?** Recommend yes, as
the third commit. It is a connection that costs every frame up to 6 ms and
has the same shape as the Hub connection. The alternative is to leave it and
file it, which leaves two kinds of connection on the render thread.

**Q4. Are the screenshot encode and image decode off-thread in this
change?** Recommend the screenshot encode worker yes (fourth commit, small,
the reply already goes through the outbox), and image decode no: it needs a
decoded-image handoff to the GL upload and touches `TextureCache`'s coupled
memo (DES-071). It costs frames, not connections, and is its own unit.

**Q5. Inbox bound and coalescing.** Recommend unbounded, no coalescing, and a
logged high-water mark. Each arrival still owes an ack in order, and the Hub
bounds what it writes. Coalescing latest-wins scenes would skip acks for
scenes that were never painted, which weakens crash attribution (DES-102).

**Q6. Replica-reading queries answered at the next frame.** Recommend yes,
with the wake making that one frame. The alternative, a per-frame snapshot
the connection thread answers from, adds a second copy of scene state to keep
consistent. Hub-side query timeouts are seconds, not 1 s waits on liveness.

**Q7. A connection-thread defect ends the Display.** Recommend yes (section
5): a deaf Display is worse than a respawned one, and DES-085's attribution
treats it as a death like any other.

## 9. ADRs this builds on or supersedes, and the draft ADR

Consulted in full: DES-002, DES-034, DES-037, DES-038, DES-090, DES-093,
DES-102. Also read for what they imply: DES-085 (crash-loop quarantine),
DES-104 (in-process screenshot), DES-071 (texture cache bounds).

- **DES-002 (IPC, `select()` polling): amended.** The transport (Unix socket,
  4-byte length-prefixed JSON, `select`) stays. Superseded: "once per frame in
  the render loop", "No threads, no asyncio", and "pairs with ImGui's
  main-thread constraint". Its own spike measured a "16 ms floor inherent to
  60 fps polling"; at 1 fps that floor is 1 s, which is this defect.
- **DES-034 (IPC and rendering are decoupled): built on.** DES-034 decouples
  what crosses the wire from what draws. This change decouples them in
  threads too, along the same line: state crosses, render calls do not.
- **DES-037 (display singleton lifecycle): preserved.** Socket-authoritative
  liveness, the two-lock order, and self-arbitrating bind are unchanged.
  `setup()` and unlink remain on the main thread with no connection thread
  running.
- **DES-038 (formal verification for concurrency): not applied.** The
  workspace rule asks for a model check on a change like this; the operator
  ruled against one for this change on 2026-12-17. The proof is the tests of
  section 7.2, and the design avoids the class by having no shared mutable
  state and no locks beyond `DisplayLog`'s.
- **DES-090 (cross-host transport): amended.** `accept_pending` "at most once
  per frame" becomes "at most once per connection-loop pass"; the bounds that
  made the cadence safe (`_MAX_PENDING`, the handshake budget) are unchanged.
  Invariants 1 and 4 hold.
- **DES-093 (the Hub never controls the Display): built on.** The Hub still
  only dials and holds content; a Display that answers promptly makes its
  redial and grace logic fire less, not differently.
- **DES-102 (a dial is a generation): built on.** Ack semantics, reply
  matching by kind, and "a reply the client misses ends the dial" are kept.
  Q2 names the one place it may later need an amendment.

Draft ADR text, to append to `DESIGN.md` after ratification:

```markdown
## DES-120: The Display's Connections Run on Their Own Thread; the Render Thread Only Paints

**Status:** PROPOSED (design mission m-2026-12-18-002). Amends DES-002 and
DES-090; builds on DES-034, DES-037, DES-093 and DES-102.

**Context.** The Display serviced its sockets once per painted frame. A
hidden or unchanging window idles to about 1 frame a second, so the Hub's 1 s
handshake, ping and grace waits expired before the Display read them. After a
Hub restart the Hub redialled every second for 60 s, each dial abandoned
before it was read, and `lux display restart` reported "did not come back".
The same cadence accepted one dial and read 64 KiB per socket per frame.

**Decision.**

- A `ConnectionThread` is the only thread that reads or writes a client
  socket. It accepts dials, sends `ReadyMessage`, identifies peers, reads and
  decodes frames, answers pings and queries that need no render state, and
  owns the cross-host listener and the terminal daemon connection. It never
  imports the replica, ImGui or GL.
- The render thread paints and applies what connections deliver. It never
  touches a socket.
- Two typed queues carry all handoff: an inbox (arrivals, departures,
  delivery reports) drained at the top of each frame, and an outbox (replies,
  ack batches, interactions) drained by the connection thread. Values are
  owned by the thread holding them.
- A scene is acked only after a swap that followed its install: the render
  thread installs arrivals at the start of a frame, holds the acks, and posts
  them after the swap. Queries that read render state are answered a frame
  later. Pongs and Ready are answered at once.
- The connection thread never blocks in a send; each socket has an output
  buffer, and a reply that cannot start draining within 1 s severs the
  client, as a missed reply does today.
- The connection thread wakes the idle render loop with `glfwPostEmptyEvent`
  when the inbox goes from empty to non-empty. The wake is best effort;
  nothing depends on it for correctness.
- The Hub's timeouts are unchanged.

**Consequences.** A Display's responsiveness no longer depends on its frame
rate. Both threads share the GIL, so "at once" is bounded by the longest
native ImGui call. The only lock is `DisplayLog`'s. A connection-thread
defect ends the Display. DES-002's "no threads" is superseded; its transport
is unchanged.

**Proof.** Tests with a stalled render thread, a stalled peer, a
single-writer stress, a thread-affinity guard, and an import rule in
`make check-layers`. No model check, by operator ruling.
```
