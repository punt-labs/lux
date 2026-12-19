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

Three more principles bound the design.

- **The Hub knows nothing about presentation.** It does not know whether a
  window is hidden, minimized or idle, or when anything was painted. What
  the Display does with a message after it has accepted it is the Display's
  business (DES-088, DES-093). Nothing in the wire protocol reports it.
- **The Hub validates; the Display only guards its own process.** The Hub
  checks a scene with the shared wire-model code (`punt_lux.wire.model`) and
  refuses a bad one to the calling agent at once, naming the bad field
  (DES-039). A scene the Hub accepted but the Display cannot install is a
  disagreement between two copies of one code base. It is not part of the
  protocol. It goes to the Display's error log (section 3.10).
- **Every message the Hub sends is acknowledged once, generically.** The
  acknowledgment says "read, decoded, queued for the renderer", nothing
  about install or paint (section 3.9). Crash attribution is the Display's
  job, not the Hub's (section 3.11).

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
| 10 | Install a scene | `RenderLoop._handle_scene`: `ImGuiRendererFactory.receive` (bind factory, wrap handlers, plot audit), `SceneReplica.handle_framed_scene`, `ClientSender.hold_ack` (deleted) | Proportional to scene size | render, inside `WorkingRecord.working_on` (3.11) |
| 11 | Install menus and theme | `ContentMessageGate.handle_agent_menus`, `handle_callback_menus`, `handle_theme` (`hello_imgui.apply_theme`) | Cheap | render |
| 12 | Manifest purge | `HubReconciliation.handle_manifest` then `scenes.departure.sweep.run` | Proportional to scenes held | render |
| 13 | Acknowledge a Hub message | Today: `FrameTurn.after_swap` then `ClientSender.release_acks`, a per-scene ack after the swap, under a 0.1 s send budget. After: `AcceptedMessage` per inbound message, sent by conn right after decode (3.9). `release_acks` is deleted | Today blocks the render thread on a slow peer, up to 0.1 s | conn |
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
| 25 | Record which scene the Display is working on | New. `WorkingRecord` marks a scene before its install, and from the start of its first paint through the swap (3.11) | One memory write per mark, no system call | render |
| 26 | Report the previous Display's death | New. `CrashFindings`, read once at start, sent to the identifying Hub as `CrashReportMessage` (3.11) | One small frame per Hub connect | conn |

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
- the terminal daemon connection's socket and its buffers (section 3.6);
- `CrashFindings`, the view of `.sock.crashed`: the previous Displays'
  deaths, until a Hub has been sent them (section 3.11).

It never imports `display.replica`, `display.renderers`, `imgui_bundle` or
`OpenGL`. A layer rule in `make check-layers` enforces that (section 7).

**Render thread** keeps everything that needs ImGui, GL, or the replica:
`SceneReplica`, `MenuReplica`, `AddressRendering`, `WidgetStateStore`,
`PendingInteractions`, the ImGui renderer factory, `TextureCache`
(including GL upload), `WindowSettings`, theme, screenshot GL read, window
placement, and `WorkingRecord` (the on-disk mark of the scene being
installed or painted, section 3.11). It never touches a socket.

**Owners after the move.** There is no supervisor class that forwards to
the old ones. `ConnectionThread` is the thread object and itself constructs
and owns `SocketListener` (accept, client set, remove), `ClientReader`,
`ClientRegistry` and the per-socket write buffers. `ClientSender` is
replaced by those write buffers (a `ClientWriter` per socket), because its
frame-deadline logic exists only to protect the render thread.
`IdentityGuard` and the identify half of `HubReconciliation` run on conn.
The entry point constructs the `ConnectionThread` and hands it to
`RenderLoop`, which uses only its `inbox` and `outbox` properties (3.2).

Two classes split along the thread line, and the split is a class change,
not a comment:

- `ContentMessageGate` becomes `ContentGate` (conn: the identity check;
  returns the sender's `HubId` or refuses) and `ContentInstaller` (render:
  `MenuReplica.replace_agent_menus`, `replace_callback_menus`,
  `WindowSettings.apply_theme`).
- `HubReconciliation` becomes `PeerIdentity` (conn: `handle_connect`,
  `_reject_test_kind_cross_host`, `_reject_unverified_cross_host`,
  `_identify`, `_preempt_stale_hub`) and `ManifestSweep` (render:
  `departure.sweep.run`). `_preempt_stale_hub` removes the stale client on
  conn, which posts `ClientDeparted` for it like any other departure.

Render-only, unchanged and not touching a socket: `RenderLoop._auto_click_buttons`
(test mode, uses `AutoClicker` and `_emit_event`), `_handle_clear` and
`_clear_all` (World-menu clear all: `dispose_all_frames`, `evict_all`,
`clear_all`), `_emit_event`, `_drain_stale_events`.

**Workers** do CPU or file work that neither of those should do: PNG encode
and write (item 19) and, if bundled, image decode (item 17). A worker has no
shared state; it takes a value in and puts a value out.

### 3.2 The handoff: two queues of typed values

Two classes, `Inbox` and `Outbox`, each wrapping a `queue.SimpleQueue`
(unbounded; `put` never blocks) and exposing typed methods, never a bare
`put(object)`. `Inbox` has `post_scene`, `post_departed`, ... for the
connection thread and `drain() -> tuple[Arrival, ...]` for the render
thread. `Outbox` has `post_reply`, `post_interaction`, ... for
the render thread and `drain() -> tuple[Outbound, ...]` for the connection
thread. `Arrival` and `Outbound` are closed unions of frozen dataclasses;
the consumer dispatches with `match` and ends with `assert_never`, so a new
value kind that is not handled fails type checking. A value is owned by the
thread that holds it: the sender does not touch it after posting.

**Connection generation.** A file descriptor number is reused by the kernel
as soon as it is closed, so an fd cannot name a client across a handoff.
`ClientGeneration` is a frozen wrapper over a monotonic integer minted by the
connection thread at accept (`SocketListener._admit`) from an
`itertools.count`, never reused in the process. Every value that names a
client carries a `ClientGeneration`, never an fd, a socket or a registry
lookup. The render thread stores it where it stored an fd (`SceneReplica`
owner records, `reassign_scenes_of`, pending interactions, and
`AddressRendering.note_connection`, which takes `str(generation)`); the
orphan sentinel `_ORPHAN_FD = -1` becomes a reserved generation. The
connection thread keeps `generation -> socket` and drops any outbound value
whose generation is no longer in that map.

This closes a defect the old code has latent and this split would make real.
Today `ClientSender` keys by socket and checks `is_client(sock)`. A queue of
`(fd, value)` could deliver one dial's query response to a new dial that
reused the fd; the Hub's `ReplySink` (`hub/reply_sink.py`) raises
`ReplyOutOfOrderError` for a response nobody is owed and retires that new
dial. With generations, a stale `Reply` or `Interaction` finds no live
generation and is discarded. (The generic acknowledgment of section 3.9 is
written by conn on the socket it just read, so it never crosses the handoff
and needs no generation.)

**Inbox, connection to render.** Drained at the top of each frame by
`FrameTurn.run`, in arrival order, before any painting. Contents:

| Value | Contents | Replaces |
|-------|----------|----------|
| `SceneArrived` | `generation`, `hub: HubId`, decoded `SceneMessage`, `arrived_at` (monotonic) | `RenderLoop._handle_scene` entry (`hub_of(sock)`, `sock.fileno()`) |
| `MenusArrived`, `CallbackMenusArrived`, `ThemeArrived` | `hub`, the message | `ContentMessageGate.*` entry |
| `ManifestArrived` | `hub`, scene ids, `live_hubs: frozenset[HubId]` computed on conn at the moment of reading | `HubReconciliation.handle_manifest` entry (`kind_of`, `_live_hubs`) |
| `ClientIdentified` | `generation`, `hub` | `RenderLoop._handle_connect` tail (`peer_hub_id_of`, `AddressRendering.note_connection`) |
| `ClientDeparted` | `generation`, `hub` resolved before the registry forgot it | `RenderLoop._on_client_disconnected` (`hub_id_of(fd)`) |
| `QueryAsked` | `generation`, the request (introspect, list-scenes, generic query that needs render state) | `ClientQueries.handle(sock, msg)` entry |
| `DeliveryReport` | event keys that were sent, deferred, dropped or refused (3.8) | the return value of `InteractionDelivery.deliver` |
| `TerminalFrames` | decoded daemon frames for the replicas | `RemoteSessionPool.pump` receive loop |
| `ConnectionsFailed` | the exception that ended the connection loop (section 5) | nothing: new, so a deaf Display ends instead of idling |

Identity checks (items 5 and 6) happen on conn before posting, so the
render thread only ever sees content from an identified fd, with its `HubId`
already resolved. That keeps DES-090 Invariant 1 (verify, then identify, then
content) unchanged and in one thread.

**Outbox, render to connection.** Drained by the connection thread on every
loop pass. Contents:

| Value | Contents | Replaces |
|-------|----------|----------|
| `Reply` | `generation`, a reply message (query response, introspect response) | `ClientSender.reply_to_client` from query handlers |
| `Interaction` | `key`, `hub_token`, the `RemoteEventHandlerInvocation` | `ClientSender.send_to_client` |
| `TerminalSend` | a daemon frame (keystrokes, attach, close) | `RemoteSessionPool.send` |
| `Stop` | none | shutdown |

Ownership of mutable state is never shared: the render thread holds the
pending-interaction buffer and the working record, the connection thread
holds the registry, the socket buffers and the crash findings.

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
`ReadyMessage` on accept; an `AcceptedMessage` for every message the Hub
sends (3.9); `PongMessage` for a ping; `list_clients`, `list_errors`,
`list_recent_events` and unknown message kinds; the identify handshake; the
`CrashReportMessage` (3.11); every protocol-level refusal (T6, Gate 2,
unidentified content, a `RejectedMessage`).

A pong says the Display is reading and alive. An accept says one message was
read and decoded. Neither says a frame was painted, and the Hub never learns
that. The Hub's keepalive and dial handshake need no change for pongs.

Must wait for the render thread, and why:

- **Scene install and paint.** Nothing reports it to the Hub. The render
  thread drains the inbox at the top of frame N and installs each arrival
  inside `WorkingRecord.working_on` (3.11). A scene that arrives while frame
  N is painting waits in the inbox until frame N+1. It is never installed
  mid-frame. If the install fails, the Display logs it and the frame shows
  the error (3.10). The Hub is told nothing.
- **Queries that read replica or ImGui state** (item 9). They are answered
  from the frame after they arrive, through the outbox. Only one query is in
  flight per dial, and the Hub matches a query response by being the one in
  flight, so a response arriving later than a pong cannot be mismatched.
  Accepts match by sequence number, pongs by the ping's `ts`
  (`hub/reply_sink.py`), so different kinds may interleave freely. Known
  bound: a screen-state query to a hidden Display that is blocked inside the
  swap can outlast the Hub's query timeout, and a timed-out query retires its
  dial (DES-102). The wake shortens the wait to one frame. It does not
  remove the case.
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
hidden and the swap itself blocks, the scene is painted late, but the
handshake, accept, pong and every connection duty are unaffected. That is the
difference from `ConnectionsFailed` (section 5), which is not best effort:
if the wake is lost, the next frame still drains the inbox, but if the
connection thread dies, nothing else will notice, so that failure is posted
and acted on.

`GlfwLibrary` gets `post_empty_event()`. The connection thread starts at
process start, before GLFW is initialised and before any window exists, so it
cannot be handed a live GLFW function. It is handed a `WakeGate`, an object
with one `threading.Event` (`is_open`) and one callable. The gate is closed
at construction and `wake()` on a closed gate does nothing. The render thread
opens it in `_on_post_init`, after GLFW is initialised, by giving it the bound
`GlfwLibrary.post_empty_event`. The render thread sets the callable first and
the event second, so a reader that sees `is_open` always sees a callable. The
connection thread therefore knows GLFW is ready by reading `is_open`, and
never by guessing. A wake lost before the gate
opens is harmless: the first frame after `_on_post_init` drains the inbox.
`wake()` reads `is_open` and then calls, so a close can land between the two.
Ordering makes that harmless. `stop()` closes the gate, posts `Stop`, and
joins the connection thread (3 s bound) before `_on_exit` returns, which is
before the window is torn down. After a successful join no wake can happen,
because the only caller is the connection thread. If the join times out, a
wake may still arrive late, so `GlfwLibrary.post_empty_event` also keeps a
stopped flag, set first in `stop()`, and returns without calling GLFW when it
is set. That shrinks the window to the few instructions between the flag read
and the call. There is no new lock: `threading.Event` is the wake flag already
listed in section 4.

Assumptions to prove in the first commit, against a **real idle
`hello_imgui` window**, not Xvfb at 25 fps: a test starts `immapp.run` with
`DisplaySetup.parameters()` overridden to `fps_idling.fps_idle = 1.0`
(`RenderLoop.run` takes an optional parameters factory for this), with
nothing to paint, then checks that (a) a Python thread's counter advances
while `run()` idles, so `immapp.run` releases the GIL; and (b) the thread
calling `post_empty_event()` makes the next `show_gui` callback run within
100 ms instead of about 1 s; and (c) the same posted event runs a frame
while the window is hidden or occluded (the case that causes the defect),
which a test that hides the window and posts the event checks. Xvfb has no
compositor, so occlusion is only approximated there (withdraw or iconify the
window). The real occluded-window check runs on the operator's display after
merge. The existing
`BrowserOpener` thread and
`DisplayLog`'s lock suggest (a); nothing proves either yet. If (a) fails the
whole design fails, and the first commit says so.

### 3.6 Terminal daemon connection

`RemoteSessionPool` is a process-wide singleton today: `RemoteSessions._pool`
is a class variable and `TerminalActivity.pump`, `retain` and `close` are
static, called from the render callbacks and from `RenderLoop._on_exit`. Two
threads cannot share that, so it splits into two instances:

- `TerminalReplicas` (render; owned by `RenderLoop`): the sessions and the
  screen model each terminal element paints, `get`, `retain_only`, and the
  `IdlingDecision` that sets `fps_idling.enable_idling`.
- `TerminalLink` (conn; owned by `ConnectionThread`): the socket,
  `RedialPolicy`, `TerminalConnection`, `AttachmentRequests` and the write
  buffer.

Decoded frames arrive as `TerminalFrames`; keystrokes, attach and close
requests leave as `TerminalSend`. `TerminalActivity.pump` shrinks to
draining frames into the replicas and setting `enable_idling`, with no I/O;
the per-frame 6 ms budget goes away. `TerminalActivity.close()` in
`_on_exit` becomes `TerminalReplicas.close()` on render, and the link is
closed by conn when it handles `Stop`. The class-level statics are deleted,
with their callers changed.

### 3.7 Render-side objects that held a socket or the registry

Each of these takes a `ClientGeneration` and a `HubId` instead of a socket,
an fd, or a registry lookup. None may import `SocketListener`.

| Object | Held today | Takes after |
|--------|-----------|-------------|
| `InteractionDelivery.deliver` and `_deliver_one` | `SocketListener.fd_for_hub_token`, `fd_to_client`, `ClientSender.send_to_client` | nothing: it offers events to `Outbox.post_interaction`; conn resolves the Hub token to a client |
| `ScreenshotQueue.request(sock)`, `_waiting`, `_read` | the requesting socket | the requester's `ClientGeneration`; the reply is `Outbox.post_reply(generation, ...)` |
| `ClientQueries.handle(sock, msg)`, `_introspect`, `_list_scenes`, `_query` | the requesting socket and `ClientSender` | `QueryAsked.generation`; replies via the outbox. The conn-answered kinds (ping, `list_clients`, `list_errors`, `list_recent_events`) are handled in `PeerIdentity`/the conn router and never reach `ClientQueries` |
| `RenderLoop._handle_scene` (`hub_of(sock)`, `sock.fileno()`, `hold_ack(sock, id)`) | socket, registry | `SceneArrived(generation, hub, scene, arrived_at)`; no ack is held |
| `RenderLoop._on_client_disconnected(fd)` (`hub_id_of(fd)`) | fd, registry | `ClientDeparted(generation, hub)` |
| `RenderLoop._handle_connect` (`peer_hub_id_of(fd)`) | fd, registry | `ClientIdentified(generation, hub)` |
| `HubReconciliation.handle_manifest` (`kind_of`, `_live_hubs`, `hub_of`) | registry | `ManifestArrived(hub, scene_ids, live_hubs)` |
| `SceneReplica.handle_framed_scene(msg, owner_fd, hub)`, `reassign_scenes_of(fd, _ORPHAN_FD)`, `FrameBook.record_owner` | fd | generation |
| `SocketListenerCallbacks` (`on_message(sock, msg)`, `on_client_disconnected(fd)`) | the render loop's handlers | deleted; conn posts to the inbox instead |

### 3.8 Interaction delivery becomes asynchronous

Today `InteractionDelivery.deliver` sends synchronously and returns
`(removed, dropped)`; `RenderLoop._flush_events` then calls
`PendingInteractions.discard_delivered` and
`SceneReplica.compensate`. A send now returns before the bytes leave, so the
outcome comes back as a `DeliveryReport` in the inbox. The rules:

- **What render holds.** `PendingInteractions` keeps every event, each in
  state `queued` or `in_flight`, plus its monotonic admit time. Render
  never forgets an event before its report.
- **Offer.** Each frame, `_flush_events` offers the `queued` events in
  pending order, one `Outbox.post_interaction(key, hub_token, event)` each,
  and marks them `in_flight`. An `in_flight` event is never offered again,
  so there are no duplicates while a report is outstanding.
- **Events queued while a report is outstanding.** `_emit_event` admits
  them as `queued` behind the in-flight ones; they are offered next frame
  and sit behind the earlier ones in the one FIFO outbox, so per-Hub order
  is the offer order.
- **Conn's outcome per event**, in outbox order: `sent` when the bytes have
  fully left the client's buffer (not when they were buffered, so a sever
  before the flush is not a loss); `dropped` when the event has no Hub token;
  `deferred` when no live client declares that token (the Hub is absent or
  mid-reconnect); `refused` when the buffer is over its cap. Once an event
  for a token is `deferred` or `refused` in a drain pass, every later event
  for that token in the pass gets the same outcome, so a Hub that connects
  mid-pass cannot see a later event before an earlier one.
- **Report handling on render.** `sent` removes the event and calls
  `SentInteractionNotice.left`. `dropped` removes it and compensates
  (`SceneReplica.compensate`, as today). `deferred` and `refused` return it
  to `queued` in its original position, and `refused` stops further offers
  that frame ("blocked stops the line" today).
- **Eviction and expiry.** `evict_all`, `drain_elements` and `expire` skip
  `in_flight` events; they are settled by their report, then compensated
  only if the outcome was `dropped`, or if a `deferred` event's element has
  been retired meanwhile. A report always arrives, including when the client
  is severed: conn reports every offered event.
- **Hub departure.** `ClientDeparted` for a Hub does not drop its pending
  events. They come back `deferred` and wait under the existing expiry for
  the Hub's redial, as they do now.

### 3.9 Every Hub message is accepted, once, by sequence number

Wire version 0.9 (section 3.12). One rule covers every message the Hub
sends the Display: scenes, menus, callback menus, theme, the scene manifest,
`ConnectMessage`, pings and queries.

- **Numbering.** The Hub's per-dial writer (`DialWriter`) numbers each
  message 1, 2, 3 in write order, under the socket lock, and adds the number
  as a top-level `seq` key when it encodes the frame (`encode_message` gains
  a `seq` argument). The writer takes the next number, encodes with it, and
  advances the counter only after the encode succeeded, so a message that
  fails to encode leaves no gap. Message classes do not carry it. Every dialer is a
  `DialGeneration`, so every dialer numbers its frames, including a
  `kind="test"` peer.
- **Acceptance.** When the connection thread has read a whole frame and
  decoded it, it writes `{"type": "accepted", "seq": N}` at once, before it
  posts the message to the inbox or answers it. "Accepted" means: read,
  decoded, queued for the renderer. It says nothing about install or paint
  and the Hub does not read it that way. A ping or a query is accepted and
  then answered with its own reply, so the keepalive costs two small frames.
- **Rejection.** The only negative form is `{"type": "rejected", "seq": N,
  "reason": R}` with `R` one of `too_large` (the frame length is over
  `MAX_MESSAGE_SIZE`, `wire/model/frame_header.py`), `undecodable`,
  `protocol_version` (the `protocol` field of `ConnectMessage` is not this
  Display's), or `out_of_order` (`seq` is not the expected next number). The
  Display knows the number a frame must have, so it can reject a frame it
  cannot decode. For `undecodable` it has already read the whole body (at
  most `MAX_MESSAGE_SIZE`), so the stream stays aligned. For `too_large` it
  discards the body only for an identified Hub peer and only up to
  `DISCARD_CAP_BYTES` (64 MiB). The discard is a per-socket state of the
  reader that drops bytes as they arrive without blocking the loop, so no
  other peer waits on it. For an unidentified peer, or a declared length over
  the cap, it sends `rejected` and closes the connection at once, so a peer
  that declares 4 GiB before identifying costs one small frame, not the
  thread. For `protocol_version` and `out_of_order` it closes after the
  frame.
- **Not acknowledged.** Messages the Display sends (`ReadyMessage`, pongs,
  query responses, interactions, the crash report) are not acknowledged.
  Every one is a reply the Hub is already waiting for, or an event with a
  local `DeliveryReport` (3.8).

What the Hub does with it, in `ReplySink` (`hub/reply_sink.py`), which holds
an accept ledger of `(seq, kind)`:

| Use | Rule |
|-----|------|
| Proof of delivery | The ledger entry is removed when `accepted` for that `seq` arrives. An `accepted` that is not the head of the ledger is skew: `ReplyOutOfOrderError`, as today for an ack. |
| Bound on unacknowledged messages | At most `MAX_UNACCEPTED` (64) entries. See "The wait at the bound" below. |
| A connected but stuck Display | Entries outstanding and `SocketLine.silent_for(D)` ends the dial as `unresponsive`. See "The stuck clock" below. `LateDisplayGrace` then waits out or reaps as it does today. |
| A rejection | The entry is removed, an ERROR line names the `seq`, the message kind and the reason, and the dial stays open for `too_large` and `undecodable`. The Hub's own checks (3.10) make those two impossible for a message it validated. |

**The wait at the bound.** `DialWriter.write` holds `SocketLine`'s one lock
(`hub/socket_line.py`) for the whole of a write, and the dial's reader needs
that lock to read. A writer that waited for an accept while holding it would
deadlock the reader that delivers the accept. So the wait happens first,
before `SocketLine.writing()`, with no `SocketLine` lock held: the writer
waits on the sink's condition (`ReplySink`, a leaf lock, released while it
waits) until the ledger has room. It then takes `writing()`, assigns `seq`,
writes, and enters the ledger entry inside that one hold, as the scene ledger
is entered today. A request lock (ping, query) may be held across the wait,
which is above the sink in the lock order of DES-102, so the order is
unchanged. Several writers can each see room and enter, so the bound is
exceeded by at most the number of concurrent writers (the replicator, a
keepalive, a query), which is a handful. It is a bound on memory and on how
far the Hub gets ahead of a slow reader, not an exact count. A writer that
waits longer than `D` without the dial progressing ends the dial as below.

**The stuck clock.** `SocketLine` keeps two clocks: `_clock` (any byte,
either way) and `_heard` (bytes from the Display; an accept counts as heard).
Its existing `is_progressing()` is `_heard.progressed_within(D)` or (a write
is under way and `_clock.progressed_within(D)`). It is the wrong test here,
because a completed write proves nothing: on a quiet dial no byte has been
heard for a long time, so every scene would read as stuck the moment it was
written. The keepalive's own use of `is_progressing()` is unchanged. The
stuck rule uses a new predicate, `SocketLine.silent_for(D)`, which is
`not _clock.progressed_within(D)` with `D` = `SCENE_WRITE_DEADLINE_SECONDS`
(about 1 s). The dial is stuck when entries are outstanding and it is silent
for `D`. Because `_clock` moves on every byte written, a scene written to an
idle dial restarts the clock at its last byte. A slow 16 MiB write or a slow
cross-host link is never silent while bytes move, and the clock starts at
the last byte of the frame. From then the Display has `D` to read the whole
frame, decode it and send the accept, and the decode time counts against
that `D`. The keepalive tick and any writer waiting at the bound evaluate
the rule. `ACCEPT_TIMEOUT_SECONDS` is not a separate constant. Test 7.2(20)
bounds the decode of a maximal frame.

The stuck rule no longer depends on frame rate. A hidden window that idles
at 1 fps accepts within one connection-loop pass. The Hub's waits stay at
1 s and the Hub knows nothing about the window.

`AckMessage`, `ReplySink.expect_drained`, `DisplayRequests.await_acks` and
the ledger of scene ids are deleted. This supersedes the receipt rules of
DES-102 (section 9).

### 3.10 Who validates, and where a disagreement goes

**The Hub validates, early.** `show` runs `SubmissionGate.first_rejection`
(`wire/model/submission_gate.py`): every element's `validate()`, the
duplicate-id scan, and the depth cap at the write seam (DES-039, DES-047).
The gate gains one check, the size of the encoded scene frame against
`MAX_MESSAGE_SIZE`, so a scene the wire would refuse is refused to the
agent. The agent gets the aggregate reason at once, naming each bad element
id and field, and the scene is not stored, replicated or sent. This code
lives in `punt_lux.wire.model`, so the Display imports the same classes to
decode.

**The Display does not validate for acceptance.** It decodes with the shared
codecs and installs. It keeps one guard: an install that raises is caught at
the install boundary in `RenderLoop._handle_scene`, so no agent input
terminates the Display (DES-043).

**A disagreement is not in the protocol.** If the Hub accepted a scene that
the Display cannot install, the Display:

1. records it in `DisplayLog` (`record_error`, severity `error`, context the
   scene id), which `error_ls` reads, and logs an ERROR line to `lux.log`;
2. replaces that scene's content in its frame with an error notice naming
   the scene and the reason (`SceneReplica` holds a `FailedInstall` in its
   place), so the person looking at the screen sees it;
3. sends the Hub nothing. The Hub's copy stays as the agent submitted it,
   and the next scene for that id replaces the Display's.

A disagreement is a bug in the shared code. The error log is where it is
found.

### 3.11 Crash attribution belongs to the Display

The Hub cannot tell which scene killed a Display, because it does not know
what the Display was doing. The Display knows. Before it installs a scene,
and from the start of a scene's first paint through the swap that follows,
it writes that scene's id to a file. If it dies, the next Display reads the
file and tells each Hub which of its scenes was in hand.

**The record.** `WorkingRecord` (`display/working_record.py`, render thread)
owns one fixed-size file, memory-mapped shared, 4096 bytes:

| Offset | Size | Field |
|--------|------|-------|
| 0 | 4 | magic `LXWR` |
| 4 | 1 | version, 1 |
| 5 | 1 | state: 0 idle, 1 working |
| 6 | 2 | payload length |
| 8 | up to 4088 | payload, UTF-8 JSON |

The payload is `{"pid": 4242, "hub": "<HubId wire token>", "scene_id":
"<id exactly as the Hub sent it>", "frame_id": "...", "phase": "install" or
"paint", "at": <wall-clock seconds>, "unproven": ["<id>", ...]}`. The `unproven` list is context for the
log and is cut to fit. A mark writes the payload and length, then sets the
state to 1. A clear sets the state to 0. A mark always follows a clear, so
state 1 means a complete payload. A write to a shared mapping is a memory
copy into the kernel's page cache: no system call, and it survives the
process dying from a signal, an abort or a native crash. It does not survive
power loss, and the Display does not need it to, since no Display state
survives power loss.

**Where it lives.** Beside the pid file, in the directory `DisplayPaths`
already manages. Two paths, both derived from the socket path as `pid_path`
is (`.sock.pid`, `service/display_paths.py`): `DisplayPaths.working_path`
(`.sock.working`, the live record) and `DisplayPaths.crashed_path`
(`.sock.crashed`, findings waiting to be reported, below). The demo stack and
tests choose their own socket path and so get their own files. Both are
created with mode 0600 and inherit the directory privacy `DisplayPaths`
enforces for the pid file. They hold scene ids and no scene content.

**Neither file is a dead file.** `DisplayPaths.ensure()` calls
`_clear_dead_files_locked`, `cleanup_stale()` and `reap_unless()` call
`_clear_dead_files`, and all of them run before or while a new Display
starts, which is exactly when the record of the Display that just died must
survive. `working_path` and `crashed_path` are therefore not part of
`_clear_dead_files`, and no `DisplayPaths` method removes them. Only
`WorkingRecord.recover` on the new Display (which moves the live record
into `.sock.crashed`) and an orderly exit of the Display that owns them
touch them. Test 7.2(25) holds `ensure()`, `cleanup_stale()` and
`reap_unless()` to this.

**When it is marked and cleared.**

- **Install.** `with record.working_on(scene, "install")` in
  `RenderLoop._handle_scene`, cleared when the install returns. A frame that
  installs three scenes marks and clears three times, so the record names the
  one in hand.
- **First paint, through the swap.** A scene is unproven from its install
  (or replacement) until the swap after its first paint has completed. The
  mark for an unproven scene's first paint is made when that scene's paint
  starts and is held until `FrameTurn.after_swap` has run. It is not
  released when the widget-building call returns, because ImGui builds draw
  data while widgets are built but the draw-data render, the GL calls and the
  swap run after that. A driver fault in those is the class DES-085 was
  about, and it happens inside the held mark.
- **One probation scene per frame.** When several scenes are unproven in one
  frame (after a restart every scene is), the record could name only one of
  them and the Hub would blame all of them for one crash: two unrelated
  crashes in 60 s would quarantine every scene. So the render thread admits
  at most one first paint per frame. `SceneReplica` keeps the unproven
  scenes in install order, and each frame promotes the oldest one that is on
  screen into the single probation slot and paints it under the mark. A
  scene in a background tab or a docked frame is not painted and so not a
  candidate until it is shown. The other unproven scenes are not painted
  that frame. A replaced scene keeps painting its previous copy until it
  reaches the slot, then the new copy is promoted and painted in the marked
  frame, so a replacement does not flicker. While the old copy is painted it
  is inert: an interaction on it is discarded (logged at DEBUG) and never
  reaches `PendingInteractions`, so no click is delivered by element id against a
  handler table the Hub has already replaced. A scene seen for the first time
  shows nothing until its slot. Patches to a proven scene are not guarded
  (section 3.11 bounds).
- **A candidate is known from the replica, not from paint.** A scene is a
  candidate for the slot only if its frame is on screen
  (`FrameBook`, `Frame.visibility.is_on_screen`, DES-088, which the Display
  owns) and the scene is in the frame's active tab, or the frame has no tabs
  (the active tab is also `FrameBook` state, DES-088). A scene in a docked
  or closed frame, or in a tab that is not selected, is unproven but not a
  candidate. Promotion means the scene's render call is admitted this frame.
  Whether anything inside it is drawn (a collapsed header, a clipped region)
  is decided inside that call and is not guarded separately. The first time
  such inner content is shown it is outside the mark. That is a stated
  bound, not a candidate test.
- **Cost, and no spin.** N candidates take N frames to appear. The render
  loop requests another frame (the render thread posts its own empty event)
  only while at least one candidate exists, and each such frame promotes one,
  so the extra frames are finite and end when the candidates run out. With 3
  unproven scenes in a background tab and nothing else there is no candidate,
  and the loop idles as it does today. The ceiling is one scene per frame: 200
  scenes at 60 fps take about 3 s, at 25 fps 8 s. A visible window shows 12
  scenes in about 12 frames, under half a second at 25 fps. A hidden window
  shows nothing, its frames are still ON_SCREEN in the replica and promote
  one per self-posted frame, and the first visible frame ends the idling.
  The Hub sees none of this, and accepts and pongs do not wait for it.
- **Clear.** The mark is cleared after the swap, on leaving an install, in
  `RenderLoop._on_exit`. There is no Python signal handler: the entry point
  leaves SIGTERM and SIGHUP at their default action, because a Python handler
  runs only on the main thread, which sits in ImGui's native loop. A SIGTERM
  during a marked paint therefore leaves the mark, which is the existing
  "killed from outside" bound. A scene that has been through a completed swap is proven and never
  marked again. Frames with nothing unproven make no mark.

**On start.** After `SocketListener.setup` has bound the socket (so this
Display is the one owner, DES-037), `WorkingRecord.recover` runs on the main
thread, before the connection thread starts. It opens `.sock.working` and
reads it. If the state is 1 and the payload parses, it produces a
`CrashFinding` (`hub`, `scene_id`, `frame_id`, `phase`, `died_pid`,
`died_at`, the wall-clock time stored in the mark's payload as `at`) and
appends it to `.sock.crashed`, a JSON list written by temporary file and
rename. It then resets `.sock.working` for its own pid. An unreadable file
is logged at WARNING and yields no finding. `CrashFindings`, owned by the
connection thread, loads `.sock.crashed` (this start's finding and any left
by earlier Displays that no Hub has yet been told about).

`.sock.crashed` is capped: at most 32 entries, the oldest dropped first, and
entries older than 24 hours are dropped when it is loaded.

**The report.** `CrashReportMessage` (Display to Hub, wire 0.9):

```json
{"type": "crash_report",
 "findings": [{"scene_id": "s-17", "frame_id": "f-3",
               "phase": "paint", "died_pid": 4242,
               "age_seconds": 3.2}]}
```

`age_seconds` is how long ago the Display died, computed by the Display at
send time from its own clock (so a Hub on another host needs no clock
agreement). The Hub places the death in its tally at that age. A finding
older than `ATTRIBUTION_WINDOW` is pruned at once and so never counts as a
fresh death toward the threshold of 2.

When a peer identifies as `kind="hub"` and passes the identity gates, the
connection thread sends one `CrashReportMessage` straight after it accepts
the `ConnectMessage`. It lists the findings whose `hub` is that peer's
`HubId`, and is empty when there are none, so the Hub always gets exactly
one. The findings stay in `.sock.crashed` until the report's bytes have
left the socket buffer to that Hub. Then conn removes those entries from the
file (temporary file and rename). If the rename fails, conn logs a WARNING
and marks the entries sent in memory, so the next dial of the same Display
does not report them again: one crash must never be counted twice toward the
threshold of 2. A Display that dies before any Hub has
identified therefore loses nothing: the next Display reads the same file.
A Hub never learns another Hub's scene ids (DES-089, DES-090). A `kind="test"`
peer gets no report. Over TLS the report goes only to a verified Hub
(DES-090 Invariant 1).

**On the Hub.** `DisplayLink.open_as_hub` opens the connection in this
order: `ConnectMessage`, then waits (up to 1 s, like the `ReadyMessage`
wait) for the `CrashReportMessage`, then the `HubManifestMessage`
(DES-068), then the replicator repaints. So a scene the report brings to
the threshold is quarantined before the repaint that would send it. If the
wait times out, the Hub logs it and goes on. The Hub waits only when it is
a `kind="hub"` dial to a 0.9 Display, which it knows from `ReadyMessage`
before it sends anything. It does not wait on a `kind="test"` dial
(`DisplayLink.to_socket`), which is never sent a report, and a pre-0.9 peer
is refused at `ReadyHandshake` before there is anything to wait for.

`CrashReportCharger` (replacing `DeathCharger`) hands each finding to
`CrashAttribution.count_crash(scene_id, age_seconds)`, then `quarantine_counted`. The
rules that stay from DES-085: `ATTRIBUTION_THRESHOLD` 2 deaths within
`ATTRIBUTION_WINDOW` 60 s quarantines the scene, because one death may be a
driver fault that coincided with a render. A quarantined scene stays in
`HubDisplay`, is never replicated, reports `status: quarantined` with a
`QuarantineRecord` (its `render_error` text now reads "the display crashed
while it was painting this scene"), reaches the owner by pull and push, and
is lifted only by the owner. A finding for a scene the store no longer
holds is logged at INFO and ignored.

**Removed from the Hub.** There is no ledger of scenes written but not
acked, no carried suspect set, no death queue, and no one-scene-at-a-time
isolation mode: `BatchSender._isolating`, `CrashAttribution.mode`,
`exit_isolation_if_stable` and `STABLE_INTERVAL` go (section 10). A death no
longer charges a batch. It charges the scene the Display named, or nothing.
The Hub still sees a Display die as an end of file or a send failure and
recovers as it does today (`SendRecovery`, `LateDisplayGrace`, the respawn
backoff), but it no longer attributes anything from the failure itself.

**Bounds, stated.**

- A crash outside every marked section (a menu, the frame chrome outside a
  probation frame, a proven scene repainted with no probation scene in the
  frame) names no scene. A crash in a frame that has a probation scene is
  named for that scene, even if the cause was a proven scene in the same
  frame. One such innocent finding is harmless, since it takes two within
  60 s to quarantine.
- A patch to a proven scene is not guarded.
- A Display killed from outside (`kill -9`, a reap) while a scene is marked
  leaves the mark. One such false mark is harmless, since it takes two
  within 60 s to quarantine.
- The in-memory "sent" flag set when the post-send rename fails does not
  survive a Display death. If the Display then dies, the next Display reads
  the entry again and reports it again, which can count one crash twice. The
  entry's `age_seconds` still places it in the tally at its true age.
- A Hub that dies after the report left the Display's buffer and before the
  Hub counted it loses that finding. The poison scene crashes the next
  Display too and is recorded again, so the cost is one more crash.
- With several Hubs on one Display, a finding names its own Hub, so another
  Hub's poison scene no longer strikes this Hub's scenes.

### 3.12 Wire version 0.9 and an old peer

`PROTOCOL_VERSION` moves from `"0.8"` to `"0.9"`
(`wire/model/messages/lifecycle.py`). Changes: `AckMessage` is replaced by
`AcceptedMessage` and `RejectedMessage`; every Hub-to-Display frame carries
`seq`; `ConnectMessage` carries `protocol`; `CrashReportMessage` is new.
Hub and Display update together, as for 0.8.

What an old peer sees:

- A 0.9 Hub dials a 0.8 Display. `ReadyHandshake` (`hub/ready_handshake.py`)
  reads `ReadyMessage.version` "0.8", refuses it with its existing "Expected
  ReadyMessage protocol 0.9" text, and the dial fails like any refused dial.
  The 0.8 Display is restarted onto 0.9 by `lux display restart`.
- A 0.8 Hub dials a 0.9 Display. Its own `ReadyHandshake` refuses
  `version` "0.9" the same way. A 0.8 Hub that skipped the check would send
  a `ConnectMessage` with no `protocol` and no `seq`. The Display answers
  `rejected` (`protocol_version`) and closes. The 0.8 Hub decodes `rejected`
  as an unknown message, logs it, and sees the dial end.
- Nothing is negotiated and no 0.8 behavior is kept.

## 4. Locks and shared state

Design rule: **no object is touched by both threads, except the two queues
and `DisplayLog`.** Because ownership is by thread, there is nothing to lock.

| Object | Owner | Other thread's access |
|--------|-------|-----------------------|
| Listening sockets, client sockets, `SocketListener`, `ClientReader`, write buffers, `ClientRegistry`, `WantWriteState`, `PeerIdentity`, `ContentGate`, the generation counter and `generation -> socket` map, the per-socket expected sequence number, `CrashFindings`, `TerminalLink` | conn | none |
| `SceneReplica`, `MenuReplica`, `AddressRendering`, `WidgetStateStore`, `PendingInteractions`, `WorkingRecord`, the unproven-scene set, `FrameTurn`'s `FrameTiming` (scene arrival to swap), `TerminalReplicas`, `ContentInstaller`, `ManifestSweep`, `TextureCache`, `WindowSettings` | render | none |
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

**Ordering keeps the manifest snapshot consistent.** `ManifestArrived.live_hubs`
is computed on conn when the manifest is read. Everything conn posted
earlier (`ClientIdentified`, `ClientDeparted`, `SceneArrived`) is earlier in
the one inbox, and render applies the inbox strictly in order, so when the
sweep runs the replica already reflects every earlier departure and arrival.
A Hub that departs after the manifest is posted has its `ClientDeparted`
after it, and is handled afterwards, exactly as today when the sweep ran
while it was live. Test 7.2(11).

**Scene timing.** `FrameTurn.scene_received` is called by render when it
installs, with `SceneArrived.arrived_at`, so the first-paint latency
(`FrameTiming`, `paint_telemetry`) still runs from the moment conn read the
scene and now includes the inbox wait. Nothing is lost.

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
- **Start.** The connection thread starts at process start: in the Display's
  entry point, after `SocketListener.setup` has bound the socket and
  `WorkingRecord.recover` has run, and before `immapp.run` creates the window.
  What follows from that:
  - `ReadyMessage` means "this process is listening". It no longer means "a
    window exists". `DisplayPaths.ensure` returns when the socket accepts, so
    it can return before a window exists. A slow window creation (the macOS
    cold-start stall that `LateDisplayGrace` covers) no longer delays `Ready`,
    accepts or pongs, so that grace fires far less.
  - The Hub may send scenes, menus and a theme before there is a window. Each
    is accepted (generic accept) and queued in the inbox, which is unbounded.
    The render thread drains it at its first frame after `_on_post_init`. The
    queued scene is installed and painted then, with its mark.
  - The crash report goes out on identify, before any paint, with or without a
    window. `WorkingRecord.recover` and `CrashFindings` need no window.
  - A screen-state query that arrives before the first frame waits in the
    inbox and is answered by that first frame. It can outlast the Hub's query
    timeout if window creation is slow (the same known bound as for a hidden
    Display in the swap, 3.4).
  - The wake does nothing before `_on_post_init` opens the `WakeGate` (3.5).
  - **A window that hangs is bounded by a startup deadline.** The entry
    point arms a timer of `STARTUP_DEADLINE_SECONDS` (90 s) before
    `immapp.run`. `_on_post_init` disarms it by setting an `Event` that the
    timer checks again immediately before acting (no lock), so a window that
    opens at the deadline is not killed. If the timer fires first, the timer
    thread itself does the minimal cleanup and exits: it logs an ERROR,
    unlinks the socket path, removes the pid file, and calls `os._exit(1)`.
    It does not join the connection thread and does not call `shutdown()`:
    the main thread is stuck in native code, and a Python handler or a
    cross-thread request to it would never run. The kernel closes every
    socket at exit, so the Hub sees each dial close. Nothing is marked in the
    working record at that point, because no scene has been installed or
    painted before `_on_post_init`, so the record is idle (state 0 or absent)
    and no scene is blamed. 90 s is above the roughly 50 s macOS cold-start stall that
    `LateDisplayGrace` covers, so a slow but healthy start is never killed.
    Without it, a GLFW or driver hang before `_on_post_init` leaves a Display
    that answers `Ready`, accepts and pongs forever with nothing painted, and
    the Hub cannot tell, because the Hub knows nothing about the window (ruling
    1). The same deadline covers `ConnectionsFailed` raised before the first
    frame, since nothing drains the inbox before the window exists, and it
    bounds how long the listening socket stays open if the connection thread
    dies before the window does. This tells the Hub nothing: the Display
    polices itself.
  - **A window that fails to open ends the process.** If `immapp.run` raises
    or returns before `_on_post_init` ran, the entry point logs an ERROR,
    stops the connection thread (which closes every client socket, so the Hub
    sees the dial close), unlinks the socket path, removes the pid file, and
    exits non-zero so the supervisor restarts it. A Display that can never
    draw must not keep accepting a Hub's scenes. This is the rule of section 5
    "Crash of the connection thread" applied to the other thread.
- **Stop.** The connection thread is a daemon thread, so a wedged thread
  can never keep the process alive. `RenderLoop._on_exit` calls
  `connection_thread.stop()`: set the stopped flag, post `Stop`, wake the
  loop, join with a 3 s bound (the bound `hub/liveness.py` uses). The
  thread closes clients, the cross-host listener and the terminal link on
  its way out. If the join times out, `_on_exit` logs it and closes the
  listening fd itself from the main thread. The cleanup is one idempotent
  `DisplayProcess.shutdown()` called from `_on_exit` and from a `finally` in
  the entry point around `immapp.run`, so it also runs when the window never opened and `before_exit` never fired.
  `DisplayProcess` lives in `display/luxd_display.py` and owns the connection
  thread, the listener, the pid file and the working record. Its idempotence
  is a plain flag set first. That is safe without a lock because `_on_exit`
  and the `finally` both run on the main thread, one after the other. The
  startup deadline path never calls `shutdown()`, so no second thread can
  enter it and no cross-thread idempotence is needed. In every case, `_on_exit` then
  unlinks the socket path, removes the pid file, and clears the working
  record (state 0) and removes its file. Unlinking while a wedged
  thread may still hold the listen fd is safe: DES-037's bind is
  self-arbitrating (probe, clean stale, atomic `bind`), so the next Display
  binds a fresh path regardless of the old inode, and the old process is
  about to exit.
- **Crash of the connection thread.** Any unexpected exception in the loop
  (a handler, an outbound item, a departure report, a pass) is logged, posts
  `ConnectionsFailed` and ends the thread; nothing is caught and carried on.
  The render thread sets the window to close, so a
  Display that cannot hear its Hub exits rather than sitting deaf. The Hub
  then sees a dead socket and its existing recovery and respawn path
  (DES-093) applies. The working record (3.11) is idle at that moment unless
  a scene was marked, so a connection-thread defect is never charged to a
  scene by accident.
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
- **Keep a per-scene receipt after the swap, and teach the Hub about
  hidden windows.** A receipt tied to paint makes the Hub depend on whether
  the window paints, which is the defect. A Hub that detects "hidden" and
  waits longer needs presentation facts in the protocol, which DES-088 and
  DES-093 keep out of it.
- **A "scene S crashed me" message from the dying Display** (rejected by
  DES-085 and still rejected: a dying process cannot be trusted to send
  it). The record is written before the work and read by the next Display.
- **Attribute from the Hub's side by isolating scenes.** It needs the Hub
  to wait on proof of paint, and it only narrows a suspect set the Display
  can name exactly.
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
probe client dials, reads `ReadyMessage`, sends `ConnectMessage` (seq 1)
then `PingMessage` (seq 2), and records the time to `Ready`, to `Accepted`
for each, and to `Pong`.

Assertion: all within 100 ms.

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
2. **Accept does not wait for the render thread.** With the render thread
   stalled (test 1), send several scenes, menus and a theme. Assert one
   `AcceptedMessage` per message arrives inside 100 ms each, in `seq` order,
   before any inbox drain, and that each message then sits in the inbox
   undelivered to the renderer. Proves the generic acknowledgment says
   "queued for the renderer" and nothing about install or paint.
3. **One peer stalled, another served.** Peer A never reads and its buffer
   is full. While A's replies are pending, the connection thread keeps
   answering peer B's `Ping` and `list_clients` inside 100 ms (measured per
   request, throughout A's stall), `FrameTurn.run` completes within one frame
   budget, `Outbox.post_*` returns at once, and A is severed at its deadline.
4. **Single writer, no interleaving.** The render side posts 1000 replies and
   accepts across 8 clients while the connection thread pongs; every client's
   `FrameReader` decodes every frame (no torn bytes) and accepts keep `seq`
   order. Run with `sys.setswitchinterval(1e-6)` to force switches.
5. **Thread affinity.** A small `ThreadOwned` guard on `ClientRegistry`,
   `SocketListener`, `SceneReplica` and `PendingInteractions` is bound to its
   owner explicitly, by calling `bind()` at thread start (the connection
   thread's `run` and `RenderLoop`'s `_on_post_init`), not at first use, so a
   wrong-thread first call is also caught. It raises `ProgrammerError` on use
   from another thread. Always on in tests, so any shared use found by the
   other tests is a failure. The guard has a unit test of its own, including
   use before `bind()`.
6. **Layer rule.** `make check-layers` gets a rule: `display/connection/`
   may not import `display.replica`, `display.renderers`, `imgui_bundle` or
   `OpenGL`, and nothing outside it may import `ClientRegistry` or the
   write buffers. A test asserts the rule is present.
7. **Wake.** The wake callback fires once on the empty-to-non-empty edge and
   not again until the inbox is drained.
8. **Shutdown.** `stop()` returns within the join bound with a client
   mid-send; the socket path is unlinked only after the join returns or times out; a
   second `RenderLoop` can bind the path immediately (DES-037).
9. **Cross-host.** The existing `CrossHostPump` stand-in test runs against
   the thread; `accept_pending` is called once per pass and a promoted
   socket reaches the content gate unidentified (Invariant 1).
10. **Failure.** Any exception in the loop (a handler, an outbound item, a
    departure report) posts `ConnectionsFailed` and ends the window.
11. **Inbox ordering across kinds.** Conn reads a scene, a Hub's
    departure, and a manifest in that order; render sees them in that order,
    and the sweep runs against a replica that already reflects the
    departure. A manifest whose `live_hubs` names a Hub that departs right
    after it is applied as the old code did.
12. **File descriptor reuse.** Client A is accepted (generation g1, fd n),
    asks a render-state query, and disconnects before render answers. Client
    B is accepted and reuses fd n (generation g2). Render then posts the
    `Reply` for g1: B receives nothing, and conn discards it. A response
    nobody is owed would make the Hub's `ReplySink` retire B's dial, so a
    Hub-side probe in the test asserts B's dial stays open. Same for an
    `Interaction` addressed to g1.
13. **Async interaction timing.** With the connection thread held back (a
    controllable stall), render offers events A, B; a report is outstanding;
    C is emitted. Assert: A and B are not re-offered, C is offered after
    them, order on the wire is A, B, C once released; `evict_all` while A is
    in flight does not compensate A; `deferred` returns an event to its
    position; a Hub that connects mid-pass does not let a later event pass an
    earlier deferred one; a client severed with unflushed events reports
    `deferred`, not `sent`; Hub departure leaves events pending and they are
    delivered after its redial.
14. **Join timeout.** A connection thread wedged in a stubbed call:
    `stop()` returns after the bound, logs, closes the listen fd from the
    caller, `_on_exit` still unlinks the path and removes the pid file, and
    a new `SocketListener.setup` binds the path.
15. **Typed handoff.** `Inbox` and `Outbox` accept only members of their
    union (a type-check test with `assert_never` in the dispatcher; a
    runtime test that an unknown value raises `ProgrammerError`).
16. **Terminal link.** `TerminalLink` and `TerminalReplicas` are separate
    instances; no class-level statics remain; a daemon frame reaches the
    replica through `TerminalFrames` and a keystroke leaves through
    `TerminalSend`.
17. **Behavior carried over.** The existing `tests/display/test_socket_server.py`
    and `test_frame_turn.py` cases are rewritten against the new owners, not
    deleted: scene routing, identity gates, manifest purge, disconnect
    cleanup, evicted-interaction compensation.
18. **Sequence and acceptance.** The Hub-side writer numbers frames 1, 2, 3
    in write order under concurrent writers. The Display accepts each by its
    `seq`. `ReplySink` pops its ledger head on each accept. An accept out of
    order raises `ReplyOutOfOrderError`. A writer at `MAX_UNACCEPTED` waits,
    and proceeds when an accept arrives.
19. **Rejection forms.** A frame over `MAX_MESSAGE_SIZE` gets `rejected`
    (`too_large`) and the next frame is read normally. A frame of bad JSON
    gets `rejected` (`undecodable`) with the expected `seq`. A
    `ConnectMessage` with a different `protocol` gets `rejected`
    (`protocol_version`) and the connection closes. A `seq` that skips gets
    `rejected` (`out_of_order`) and the connection closes. The Hub logs
    each at ERROR and keeps the dial for the first two.
20. **Connected but stuck.** A Display stub that reads frames and never
    accepts: with entries outstanding and `silent_for(D)`, the dial ends
    `unresponsive`. An idle dial (nothing sent or heard for 60 s) that is then
    sent a scene is not stuck at the moment of the write: the write restarts
    the clock, and the accept arrives within 100 ms. The same stub accepting within 100 ms while the
    render driver idles at 1 fps never trips it. A slow write (a 16 MiB frame
    drip-fed over several `D`) never trips it while bytes move, and the
    clock starts at the last byte written. Decode time counts against `D`:
    a frame of `MAX_MESSAGE_SIZE` bytes is read and decoded by the connection
    thread and its accept is sent within `D / 2`. If that fails on CI, the
    first remedy is a decode worker (section 4), not a longer `D`. The Hub
    side of this test has no window, no presentation fact and no paint
    receipt anywhere in it.
21. **Early validation.** A scene with a bad element field is refused by
    `show` with the element id and field named, and nothing reaches the
    store, the replicator or the wire. A scene whose encoded frame is over
    `MAX_MESSAGE_SIZE` is refused the same way.
22. **Disagreement goes to the log.** The Display is given a scene the Hub
    accepted but whose install raises. `DisplayLog.error_ls` shows it,
    `lux.log` has an ERROR line, the frame renders the error notice, and no
    message of any kind goes to the Hub.
23. **Working record.** `WorkingRecord` marks before install and clears on
    leaving it. For a first paint it marks at the start of the paint and
    holds the mark through the swap: a fault injected in the draw-data render
    and one injected in the swap both leave the scene marked. A frame with
    nothing unproven makes no mark. With 12 scenes unproven, exactly one is
    painted per frame, oldest first and only if on screen, 12 frames show all
    of them, and a replaced scene keeps painting its old copy until its slot.
    While a candidate exists the loop requests another frame (a test with the
    idle driver at 1 fps sees the next frame at once). With 3 unproven
    scenes in a background tab and nothing else, there is no candidate and
    the loop idles: no self-posted event over a 3 s run. Selecting the tab
    makes them candidates and they are painted one per frame. A click on the
    old copy of a replaced scene is discarded. A subprocess marks
    a scene and is killed with SIGKILL: the next `recover` returns that
    finding. A torn or unreadable file yields no finding and a WARNING. Both
    files are created 0600 beside the pid file.
24. **Crash report and quarantine.** A new Display with a finding for Hub H
    sends H exactly one `CrashReportMessage` after it accepts H's
    `ConnectMessage`, an empty one when none, and sends another Hub nothing
    and a `kind="test"` peer nothing. The finding stays in `.sock.crashed`
    until the report has left the send buffer, then is removed. A Display
    killed before any Hub identifies leaves the finding for the next
    Display. `open_as_hub` waits for it before the manifest, and does not
    wait on a `kind="test"` dial. Two reports naming the same scene within 60 s quarantine it in
    `HubDisplay` before the repaint pushes it. One report does not. A scene
    in a docked frame, first painted after a restart, is named when it
    crashes the first paint. With 12 scenes unproven, a crash is named for
    the one in the probation slot, never for the other 11.
25. **Records survive `DisplayPaths`.** With a state-1 `.sock.working` and
    a `.sock.crashed` in place, `ensure()`, `cleanup_stale()` and
    `reap_unless()` each leave both intact, and `WorkingRecord.recover`
    on the next Display still returns the finding.
26. **A writer at the bound is released by an accept.** `MAX_UNACCEPTED`
    entries are outstanding, a writer blocks waiting for room holding no
    `SocketLine` lock (asserted with the lock free), the reader thread takes
    `SocketLine.reading()`, delivers an accept, and the writer proceeds.
    The test has a timeout and fails on a deadlock. A writer at the bound on
    a dial that never accepts ends the dial `unresponsive` after `D`.
27. **`too_large` cannot wedge the loop.** An unidentified peer that
    declares a 4 GiB frame gets `rejected` and a close, and another peer is
    served throughout. An identified Hub that sends a frame one byte over
    `MAX_MESSAGE_SIZE` gets `rejected`, its body is discarded without blocking, and
    the next frame is read. A declared length over `DISCARD_CAP_BYTES` gets
    `rejected` and a close even from an identified Hub.
28. **No gap in `seq`.** A message that fails to encode consumes no number:
    the next message carries the next number and the Display accepts it
    without an `out_of_order`.
29. **Listening before the window exists.** Window creation is delayed by a
    test hook (`_on_post_init` waits on an `Event`). A Hub-side probe dials,
    gets `Ready` inside 100 ms, sends `Connect`, a manifest and a scene, and
    gets an `Accepted` for each inside 100 ms. The crash report for an
    identified Hub arrives before any paint. A render-state query waits.
    Releasing the hook opens the `WakeGate`, the first frame drains the
    inbox, the queued scene is installed and painted (its mark is set and
    cleared) and the query is answered. `wake()` called before the gate opens
    does nothing and raises nothing.
30. **A window that fails to open ends the process.** A subprocess Display
    whose window factory raises exits non-zero, closes the Hub-side probe's
    dial (the probe reads end of file), unlinks the socket path and removes
    the pid file. The same outcome when `immapp.run` returns without having
    called `_on_post_init`. A third case: a child process whose main
    thread blocks in a native call (not a Python sleep) in place of the window
    factory, with the startup deadline overridden to 2 s. The process exits
    with status 1 within the deadline plus 1 s, the probe's dial closes, the
    socket path is unlinked and the pid file is removed, with no join and no
    `shutdown()`. A fourth: `ConnectionsFailed` before the first frame ends
    the process at the deadline, not never, and the probe sees its dial close.
    A fifth: `_on_post_init` runs just before the deadline fires and the timer
    does not exit the process.

### 7.3 Real entry point

The leader runs the demo stack from this branch, restarts the Hub against a
running Display and confirms the Display's `Ready` and pongs, using
`demo_stack events` and `inspect`, plus a screenshot of a scene sent
afterwards. With at least 12 scenes live, the demo restarts the Display and
takes a screenshot sequence to check that the scenes appear staggered, one
per frame, and that all are there within a second. The Xvfb Display paints 25 fps, so it cannot show the original
defect; the unit tests in 7.1 and 7.2 are the proof of the defect. The
operator's real Display is not a test bed. After the merge the leader runs
`make reload && lux display restart` on it from `main` and reads `lux.log`
for a clean first dial.

### 7.4 Commit order

Each commit passes `make check`.

1. The failing 7.1 test and the GIL and wake assumption checks.
2. `ConnectionThread` (started at process start, section 5), the two queues, one writer per socket, and moving
   accept, `Ready`, read, identify, pong and the conn-side queries;
   `RenderLoop` consumes the inbox. Wire 0.9 lands here, on both tiers: the
   sequence number, `AcceptedMessage` and `RejectedMessage` in place of
   `AckMessage`, the accept ledger in `ReplySink`, the stuck rule. Scene,
   menu, theme, manifest and interactions go through the queues in this
   commit, because the single writer rule needs them.
3. Crash attribution moves to the Display: `WorkingRecord`, `CrashFindings`,
   `CrashReportMessage`, `CrashReportCharger`, and the removal of isolation
   mode and the suspect machinery (section 10). The Hub's early size check
   in `SubmissionGate` and the Display's install-failure path (3.10) are in
   this commit.
4. The terminal daemon connection (section 3.6).
5. The screenshot encode worker (item 19).
6. ADR text appended to `DESIGN.md`, `system.tex` updated, the formal models
   edited or retired (section 10.4), and the docs the change makes false
   corrected (`docs/architecture/display-server.tex`, `CLAUDE.md` module
   table and its "Ready version" sentence, `docs/display_lifecycle.tex` and
   `docs/display_restart_readiness.tex`, whose wording equates `Ready` with a
   window).

Callers that treat `Ready` as "a window exists" change to wait for the first
successful `display_info` instead: `lux display start` and `restart` (CLI),
`tools/demo_stack`, and the `display_restart_readiness` model's wording.
The CLI's "did not come back within 30s" bound is checked against this: a
macOS cold start can stall about 50 s before the first frame, so the wait for
the first `display_info` takes the startup deadline (90 s) plus 5 s as its
bound, and the documentation commit states that number in the CLI help and
the error text.

No new model is written for the Display-side working record, the crash
report, the probation slot or the connection thread. The operator ruled that
this concurrency work does not need a model check, and the tests of
section 7.2 are the proof. The models that describe the removed Hub-side
mechanism are edited or retired, not extended.

## 8. Decisions

The operator ruled on each question the design raised.

1. **The connection thread starts at process start.** Not at `post_init`.
   The design accepts the consequences in section 5 "Start": `ReadyMessage`
   means the process is listening, messages are accepted and queued until the
   render thread starts, the wake goes through a `WakeGate` that opens after
   GLFW is initialised, screen-state queries wait in the inbox, and a window
   that fails to open ends the process.
2. **The terminal daemon connection moves in this change.** `TerminalLink`
   on the connection thread, `TerminalReplicas` on the render thread (3.6).
   The only thread that touches a socket is the connection thread.
3. **Screenshot PNG encoding moves to a worker in this change.** The render
   thread reads the pixels and the worker encodes and writes. Image decoding
   stays on the render thread and is filed as Linear PL-2242, "Decode images
   off the Display's render thread". It needs a decoded-image handoff to the
   GL upload and touches `TextureCache`'s coupled memo (DES-071).
4. **The inbox is unbounded, with no merging.** Its peak size is logged. The
   Hub bounds what it writes (`MAX_UNACCEPTED`). Coalescing superseded scenes
   is not in this change.
5. **Screen-state queries are answered by the render thread on its next
   frame.** The wake makes that one frame.
6. **A connection-thread defect logs and ends the Display.** A deaf Display
   is worse than a respawned one. The working record is idle at that point,
   so no scene is blamed. The Hub reconnects and resends, and a repeating
   fault is attributed by the crash report.

## 9. ADRs this builds on or supersedes, and the draft ADR

Read in full for this design: DES-002, DES-034, DES-037, DES-038, DES-039,
DES-068, DES-085, DES-090, DES-093, DES-102. Also read: DES-043 (crash
freedom), DES-047 (the write seam), DES-088 (the Display owns frame
visibility), DES-071 (texture cache bounds), DES-104 (in-process
screenshot).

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
  running. The working record sits beside the pid file and follows its
  lifecycle.
- **DES-038 (formal verification for concurrency): not applied.** The
  workspace rule asks for a model check on a change like this; the operator
  ruled against one for this change on 2026-12-17. The proof is the tests of
  section 7.2, and the design avoids the class by having no shared mutable
  state and no locks beyond `DisplayLog`'s. The two models of the removed
  attribution mechanism are retired (section 10), not extended.
- **DES-039 (self-validating elements): built on.** The Hub validates a scene
  with the shared wire-model code and refuses a bad one to the agent. This
  design adds an encoded-size check to `SubmissionGate` and states that the
  Display does no primary validation.
- **DES-043 (crash freedom): built on.** An install that raises is caught at
  the install boundary and reported to the Display's error log.
- **DES-068 (manifest on identify): preserved.** The manifest is still sent
  right after identifying and before any scene. The Display's crash report
  (Display to Hub) now sits between the `ConnectMessage` and the manifest.
- **DES-085 (crash-loop quarantine): superseded in part.** Superseded: the
  mechanism that finds the suspect. The Hub no longer attributes a death to
  a batch, a probed singleton or a carried suspect set. There is no
  `isolating` send mode, no `STABLE_INTERVAL`, no `count_death` over a suspect
  set. The Display names the scene (3.11) and the Hub counts that scene.
  Kept: the threshold of 2 deaths in 60 s, quarantine as a replication
  decision (the scene stays in `HubDisplay`), the `QuarantineRecord`, pull
  and push notification, un-quarantine only by the owner, the respawn
  backoff, and the focus-on-show rule. DES-085 rejected "a 'scene S crashed
  me' message from the dying Display". That stays rejected: the report comes
  from the next Display, from a record written before the work.
- **DES-088 (the Display owns frame visibility): built on.** Visibility,
  minimized or idle, is the Display's, and the Hub stays ignorant of it.
- **DES-090 (cross-host transport): amended.** `accept_pending` "at most once
  per frame" becomes "at most once per connection-loop pass"; the bounds that
  made the cadence safe (`_MAX_PENDING`, the handshake budget) are unchanged.
  Invariants 1 and 4 hold. The crash report goes only to a verified,
  identified Hub and names only that Hub's scenes.
- **DES-093 (the Hub never controls the Display): built on.** The Hub still
  only dials and holds content; a Display that answers promptly makes its
  redial and grace logic fire less, not differently.
- **DES-102 (a dial is a generation): superseded in part.** Superseded: the
  receipt rules. "An ack means a frame survived the scene", the per-generation
  ledger of scene ids and its `scene_id` cross-check, the suspect set captured
  from that ledger (the carried set, the drain-before-capture rule, the
  display-ended and unresponsive charges), "the isolation probe waits on the
  ack", and the bounds written about ack-before-first-paint and a minimized
  window. They are replaced by the sequence-numbered accept ledger (3.9).
  Kept: a dial is a generation and replies reach only the dial that asked;
  `DisplayConnection` knows only the current dial; the request locks and the
  lock order; only a query timeout retires at the request layer; "a reply
  nobody is owed is skew"; the retire causes (display, hub, unresponsive) and
  the first-cause-wins settlement that decides them; the one-second send
  timeout; and "a reply the client misses ends the dial".

Draft ADR text, to append to `DESIGN.md` after ratification:

```markdown
## DES-120: The Display's Connections Run on Their Own Thread; Every Hub Message Is Accepted by Sequence Number; the Display Attributes Its Own Crashes

**Status:** PROPOSED (design mission m-2026-12-18-002). Amends DES-002 and
DES-090. Supersedes in part DES-102 (the receipt rules) and DES-085 (the
attribution mechanism). Builds on DES-034, DES-037, DES-039, DES-043,
DES-068, DES-088 and DES-093.

**Context.** The Display serviced its sockets once per painted frame. A
hidden or unchanging window idles to about 1 frame a second, so the Hub's 1 s
handshake, ping and grace waits expired before the Display read them. After a
Hub restart the Hub redialled every second for 60 s, each dial abandoned
before it was read, and `lux display restart` reported "did not come back".
The same cadence accepted one dial and read 64 KiB per socket per frame.
DES-102 tied a per-scene ack to a completed swap, and DES-085 used those
acks to find a crashing scene, so the Hub's behavior depended on whether the
window painted.

**Decision.**

- A `ConnectionThread` is the only thread that reads or writes a client
  socket. It starts at process start, before the window exists. It accepts
  dials, sends `ReadyMessage` (the process is listening, not a window
  exists), identifies peers, reads and decodes frames, answers pings and
  queries that need no render state, and owns the cross-host listener and
  the terminal daemon connection. It never imports the replica, ImGui or GL.
  Messages that arrive before the window exists are accepted and queued. A
  window that fails to open ends the process.
- The render thread paints and applies what connections deliver. It never
  touches a socket, an fd or the client registry.
- Every client is named across the handoff by a monotonic
  `ClientGeneration` minted at accept, never by an fd, so a reused fd cannot
  receive another dial's reply. The connection thread discards values for
  ended generations.
- Two typed queues carry all handoff: an inbox and an outbox. Values are
  owned by the thread holding them.
- The connection thread never blocks in a send. Each socket has an output
  buffer, and a reply that cannot start draining within 1 s severs the
  client.
- The connection thread wakes the idle render loop with `glfwPostEmptyEvent`
  when the inbox goes from empty to non-empty, through a gate that opens
  once GLFW is initialised. The wake is best effort. The inbox is unbounded
  and its peak is logged. Screen-state queries are answered on the render
  thread's next frame. A connection-thread defect logs and ends the Display.
  Screenshot encoding moves to a worker. Image decoding stays on the render
  thread (PL-2242).
- **The Hub knows nothing about presentation.** It does not know whether a
  window is hidden or idle, or when anything was painted.
- **Every message the Hub sends gets one generic acknowledgment.** The Hub
  numbers its frames per dial with `seq`. The Display's connection thread
  sends `accepted` with that `seq` as soon as it has read and decoded the
  frame: read, decoded, queued for the renderer, nothing about install or
  paint. A transport-level `rejected` (frame too large, undecodable, wrong
  protocol version, out of order) is the only negative form. The Hub uses
  the acknowledgment for proof of delivery, a bound on unacknowledged
  messages, and detection of a connected but stuck Display. Per-scene
  receipts tied to a swap are removed.
- **The Hub validates a scene early** with the shared wire-model code and
  refuses a bad one to the agent. A scene the Hub accepted and the Display
  cannot install is not in the protocol: the Display logs it to its error
  log and shows the error in the frame.
- **The Display attributes its own crashes.** Before installing a scene,
  and from the start of its first paint through the swap, the render thread
  marks it in a memory-mapped record beside the pid file, and admits one
  first paint per frame so the mark names one scene. The next Display moves
  the record into a findings file and sends each identifying Hub a
  `crash_report` naming that Hub's scene, removing the finding once the
  report has left its send buffer. The record files are not among the files
  `DisplayPaths` clears. The Hub counts the report and quarantines a scene
  reported twice in 60 s. The Hub's isolation mode, suspect sets and death
  queue are removed.
- Wire version moves from 0.8 to 0.9. Hub and Display update together.
- The Hub's timeouts are unchanged.

**Consequences.** A Display's responsiveness no longer depends on its frame
rate, and the Hub no longer needs to know whether it paints. Both threads
share the GIL, so "at once" is bounded by the longest native ImGui call. The
only lock is `DisplayLog`'s. A connection-thread defect ends the Display.
DES-002's "no threads" is superseded; its transport is unchanged. Crash
attribution is exact to the scene being installed or first painted, and
blind to a crash outside such a section. The Hub's batch sender, replicator
and recovery lose their ledger and isolation machinery.

**Proof.** Tests with a stalled render thread, a stalled peer, a
single-writer stress, a thread-affinity guard, an import rule in
`make check-layers`, sequence and rejection tests, a killed-process record
test and a Hub quarantine test. No model check, by operator ruling.
```

## 10. What changes

Paths are under `src/punt_lux/` unless they start with `packages/`. Where a
class is deleted its callers are changed in the same commit.

### 10.1 Hub side

| File | Class or member | Change |
|------|-----------------|--------|
| `hub/reply_sink.py` | `ReplySink` | The ledger of `SceneId` becomes an accept ledger of `(seq, kind)`. `_deliver_ack` becomes `_deliver_accept` (head match by `seq`). `expect_drained` is deleted. `REPLY_TYPES` swaps `AckMessage` for `AcceptedMessage` and `RejectedMessage`, and adds `CrashReportMessage`. `capture` no longer returns scenes owed. |
| `hub/reply_waiters.py` | `ReplyWaiters` | `expect_drained_locked` and `ledger_emptied_locked` deleted. New `expect_crash_report`. `ReplyOutOfOrderError` stays. |
| `hub/dial_generation.py` | `DialGeneration` | `owe_ack` on write becomes a `seq` assigned and ledgered on every write. `expect_drained` and `owed_acks` deleted. |
| `hub/socket_line.py` | `SocketLine` | New `silent_for(window)`, which is `not _clock.progressed_within(window)`. `is_progressing()` and its keepalive use are unchanged. |
| `hub/dial_writer.py` | `DialWriter` | Assigns `seq` under the socket lock and passes it to the encoder. Waits at `MAX_UNACCEPTED`. |
| `hub/dial_reader.py`, `hub/display_replies.py` | `DialReader`, `DisplayReplies` | Route `accepted` and `rejected` instead of `ack`. A rejection is logged at ERROR. |
| `hub/dial_end.py`, `hub/settlement.py`, `hub/display_connection.py` | `DialEnd`, `Settlement`, `DisplayConnection._capture` | Keep the first-cause-wins decision of display, hub or unresponsive. Delete the capture of a suspect ledger. The no-progress check raises `unresponsive` from the accept rule. |
| `hub/suspect_book.py`, `hub/death_queue.py`, `hub/dial_death.py`, `hub/death_charger.py` | `SuspectBook`, `DeathQueue`, `DialDeath`, `DeathCharger` | Deleted. `CrashReportCharger` replaces `DeathCharger`. |
| `hub/replicator_ports.py` | `DeathQueuePort`, `DisplayProbe`, `ClientProvider.take_deaths`, `forgive` | `DeathQueuePort` and `DisplayProbe` deleted. `take_deaths` and `forgive` removed from `ClientProvider`. |
| `hub/display_requests.py` | `DisplayRequests` | `await_acks` deleted. `probe_alive` and `ping` stay. |
| `hub/batch_sender.py` | `BatchSender`, `_PROBE_TIMEOUT_SECONDS` | `_isolating`, the probe timeout and `charge_deaths` deleted. `_push` always batches. `DeathCharger` is no longer constructed here. |
| `hub/crash_attribution.py` | `CrashAttribution` | `mode`, `_mode`, `exit_isolation_if_stable`, `STABLE_INTERVAL` and the suspect-set `count_death` deleted. New `count_crash(scene_id, age_seconds)`. `ATTRIBUTION_THRESHOLD` and `ATTRIBUTION_WINDOW` unchanged. `quarantine_counted` stays. |
| `hub/replicator.py` | `HubReplicator._tick_stability`, `_push_cycle` | No death charge and no isolation exit on the idle tick. `reset_backoff_if_stable` stays. `STABLE_INTERVAL` references removed. |
| `hub/recovery.py` | `SendRecovery` | Docstring and `_heal` stop mentioning charging. The reap and reconnect logic is unchanged. |
| `hub/late_display_grace.py` | `LateDisplayGrace` | No change to the wait-or-reap decision, `GRACE_CONNECT_SECONDS` or `LATE_GRACE_SECONDS`. `forgive` calls and the "death forgiven" log fate are removed. `LATE_VERDICT_LIMIT` now counts a Display that serves a handshake but accepts no push. It fires far less, because a hidden Display now serves the handshake in time. |
| `hub/display_link.py`, `hub/clients.py` | `DisplayLink.open_as_hub`, `take_deaths`, `forgive`, `ClientRegistry._connect_and_reconcile` | `open_as_hub` sends `ConnectMessage`, waits for the crash report, hands it to `CrashReportCharger`, then sends the manifest. `take_deaths` and `forgive` deleted. |
| `hub/ready_handshake.py` | `ReadyHandshake` | Compares `PROTOCOL_VERSION` as before. Now 0.9. |
| `hub/keepalive_ports.py`, `hub/liveness.py` | keepalive | No change. The ping is accepted and answered. |

### 10.2 Display side

| File | Class or member | Change |
|------|-----------------|--------|
| `display/client_sender.py` | `ClientSender` | Deleted. Per-socket write buffers on conn replace it (3.3). `hold_ack` and `release_acks` go. |
| `display/frame_turn.py` | `FrameTurn.after_swap` | No `release_acks`. Marks the swapped scenes proven and clears `WorkingRecord`. Drains the inbox at the top of the frame. |
| `display/render_loop.py` | `RenderLoop._handle_scene`, `_on_post_init`, `_on_exit` | Installs inside `WorkingRecord.working_on`. Catches an install failure into `DisplayLog` and `FailedInstall`. Opens the `WakeGate` in `_on_post_init` and disarms the startup deadline. `WorkingRecord.recover` is not here: it runs in the entry point after `setup`, before the thread starts. |
| `display/socket_server.py`, `display/client_reader.py`, `display/client_registry.py`, `display/want_write_state.py` | `SocketListener`, `ClientReader`, `ClientRegistry`, `WantWriteState` | Move to `display/connection/` under conn ownership. The reader checks `seq` and writes accepts and rejects. |
| `display/connection/` (new) | `ConnectionThread`, `Inbox`, `Outbox`, `ClientGeneration`, `ClientWriter`, `CrashFindings` | New (sections 3.1 to 3.3, 3.11). |
| `display/working_record.py` (new) | `WorkingRecord`, `CrashFinding` | New (3.11). |
| `display/replica/` | `SceneReplica` | Holds the unproven-scene set and `FailedInstall`. Keys owners by `ClientGeneration`. |
| `display/hub_reconciliation.py`, `display/content_message_gate.py` | `HubReconciliation`, `ContentMessageGate` | Split along the thread line into `PeerIdentity` and `ManifestSweep`, `ContentGate` and `ContentInstaller` (3.1). |
| `display/interaction_delivery.py`, `display/pending_interactions.py`, `display/screenshot_queue.py`, `display/client_queries.py` | per 3.7 and 3.8 | As in those sections. |
| `service/display_paths.py` | `DisplayPaths` | New `working_path` and `crashed_path`. Neither is added to `_clear_dead_files`, and no `DisplayPaths` method removes them (3.11). |
| `display/working_record.py` (new) | `WorkingRecord.recover`, orderly exit | The only code that touches the two files: recover moves a state-1 record into `.sock.crashed`, the connection thread removes reported entries, `_on_exit` removes the live record. |
| `display/glfw_loader.py` | `GlfwLibrary` | New `post_empty_event`. |
| `display/connection/wake_gate.py` (new) | `WakeGate` | New (3.5). |
| `display/luxd_display.py`, `display/__main__.py` | entry point | Starts `ConnectionThread` before `immapp.run`, calls `DisplayProcess.shutdown()` from a `finally`, and exits non-zero when the window never opened (section 5). |

### 10.3 Wire (shared package)

| File | Class or member | Change |
|------|-----------------|--------|
| `packages/punt-lux-client/src/punt_lux/wire/model/messages/lifecycle.py` | `AckMessage`, `PROTOCOL_VERSION`, `LifecycleCodecs.register` | `AckMessage` deleted. Version "0.9". Codecs registered for the new messages. |
| `packages/punt-lux-client/src/punt_lux/wire/model/messages/acceptance.py` (new) | `AcceptedMessage`, `RejectedMessage` | New. |
| `packages/punt-lux-client/src/punt_lux/wire/model/messages/crash_report.py` (new) | `CrashReportMessage`, `CrashFinding` | New. `CrashFinding` carries `scene_id`, `frame_id`, `phase`, `died_pid` and `age_seconds`. |
| `packages/punt-lux-client/src/punt_lux/wire/model/messages/connect_message.py` | `ConnectMessage` | Gains `protocol`. |
| `packages/punt-lux-client/src/punt_lux/wire/model/framing.py` | `encode_message` | Gains a `seq` argument that adds the top-level key. The reader exposes it. |
| `packages/punt-lux-client/src/punt_lux/wire/model/submission_gate.py` | `SubmissionGate` | Gains the encoded-size check. |

### 10.4 Docs and models

`make check-models` runs one script that touches these models:
`scripts/verify_late_display_grace_model.sh`. It type-checks and model-checks
`docs/late_display_grace.tex` and nine fidelity controls. The other models
below are regression artifacts that no make target runs. Each is edited or
retired so no document describes the removed mechanism.

| File | Change |
|------|--------|
| `docs/late_display_grace.tex` | Edit. Drop the `death` state, `DeathQueue`, `ChargeDeath`, the death-forgiveness steps and the `lateServed` forgiveness. Keep the wait-or-reap decision, the streak bound and the stop and reconnect interruptions. |
| `docs/late_display_grace_serving_keeps_death_buggy.tex`, `late_display_grace_stop_keeps_death_buggy.tex`, `late_display_grace_reconnect_keeps_death_buggy.tex` | Retire. They reproduce a defect in a death that no longer exists. |
| `scripts/verify_late_display_grace_model.sh` | Remove `serving_keeps_death`, `stop_keeps_death` and `reconnect_keeps_death` from the `variants=(...)` array at line 113 and delete their `check_model` lines (131, 132, 134). Restate or remove the checks that speak of the death: `L6`, `L7`, `L8`, `L7-chargeable`, `R-charge-after-reap` (its `ChargeDeath`), `R-forgive` (`lateServed` and `death`) and `R-abort-reconnect` (its `death = fset` guard, restated as a reconnect alone). `R-reap-gone`, `R-reap-bound`, `R-final-redial`, `R-reap-at-final-bound`, `R-abort-stop`, `R-protocol-error` and `R-grace-stopped` stay if the model no longer needs `death` for them. The implementer reads the model to decide each. |
| `docs/crash_attribution.tex`, the nine `docs/crash_attribution_*_buggy.tex` and `_inflight_ack_drain.tex` controls, `docs/crash_attribution_coverage.md` | Retire. They model the ledger and suspect set. |
| `docs/display_crash_loop.tex`, `display_crash_loop_buggy.tex`, `display_crash_loop_earlyexit_buggy.tex` | Retire. They model batching and isolation. |
| `docs/dial_settlement.tex`, its controls and `docs/dial_settlement_coverage.md` | Edit. Keep the first-cause-wins decision of display, hub or unresponsive and its settle-or-ask rules. Drop the ledger capture, the drain-before-capture rule and the controls that reproduce a capture defect. The implementer reads each control and keeps those that still reproduce a defect in what remains. |
| `docs/hub_replicator.tex`, `hub_replicator.pdf`, `hub_replicator_coverage.md` | Edit. Remove isolation mode and the carried suspects, keep batching, restore and backoff. Rebuild the PDF with the `.tex`. |
| `docs/listener_lifecycle.tex`, its `_buggy.tex` controls and `listener_lifecycle_coverage.md` | Edit. The ack ledger becomes the accept ledger with head match by `seq`. Controls named for acks (`ack_key_only`, `stale_reply`, `pong_unkeyed` and the like) are restated or retired by reading each. |
| `docs/architecture/system.tex`, `docs/architecture/display-server.tex`, `CLAUDE.md` | Updated in the documentation commit. |

## 11. Sequence diagrams

One diagram per operation. In each, the Hub event loop is the async
server that hosts MCP and REST. The Hub link threads are the replicator,
the reader of the Display dial, and the keepalive. A message with `seq` is
a Hub-to-Display frame.

### 11.1 Connect

```mermaid
sequenceDiagram
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    Note over RT: window hidden, idling near 1 fps
    HEL->>HLT: start replicator and keepalive
    HLT->>CT: dial the Unix socket
    Note over CT: the kernel queued the dial, the thread accepts within one pass
    CT->>HLT: Ready, protocol 0.9
    HLT->>CT: Connect seq 1, kind hub, HubId, protocol 0.9
    CT->>HLT: Accepted seq 1
    CT->>CT: identify the peer, check identity gates
    CT->>HLT: CrashReport with findings for this HubId, maybe none
    CT->>RT: inbox ClientIdentified, wake the loop
    HLT->>HLT: count each finding, quarantine a scene reported twice in 60 s
    HLT->>CT: HubManifest seq 2
    CT->>HLT: Accepted seq 2
    CT->>RT: inbox ManifestArrived
    Note over RT: at its next frame the render thread applies identify then manifest in order
    Note over HLT: the replicator then repaints the live scenes, see 11.3
```

### 11.2 Liveness

```mermaid
sequenceDiagram
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    Note over HLT: keepalive tick, no accept or other byte for a while
    HLT->>CT: Ping seq 9, ts t
    CT->>HLT: Accepted seq 9
    CT->>HLT: Pong, ts t
    HLT->>HEL: display connected
    Note over RT: the render thread is not involved and may be idling
    alt no Accepted and no byte for 1 s while a message is outstanding
        HLT->>HLT: end the dial as unresponsive
        HLT->>CT: redial with a one second handshake wait
        Note over HLT: served means wait it out, never served in 60 s means reap it
    end
```

### 11.3 Show a scene

```mermaid
sequenceDiagram
    participant AG as Agent or app
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    AG->>HEL: show scene
    HEL->>HEL: SubmissionGate, element validate, duplicate ids, size
    alt scene is invalid
        HEL-->>AG: rejected, names each bad element id and field
    else scene is valid
        HEL->>HEL: store in HubDisplay, mark dirty
        HEL-->>AG: ok, no wait for the Display
        HLT->>HLT: drain the dirty batch, encode with seq
        HLT->>CT: Scene seq 12
        CT->>CT: read the frame and decode it
        CT->>HLT: Accepted seq 12
        CT->>RT: inbox SceneArrived, wake the loop if it was empty
        Note over HLT: Accepted clears the ledger entry, it says nothing about paint
        RT->>RT: top of next frame, drain the inbox
        RT->>RT: mark scene in the working record, install, paint, clear the mark
        RT->>RT: swap, the scene is now proven
        opt install raises
            RT->>RT: error to DisplayLog and lux.log, the frame shows the error
            Note over RT,HLT: nothing is sent to the Hub
        end
    end
```

### 11.4 User click

```mermaid
sequenceDiagram
    participant AG as Agent or app
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    RT->>RT: user clicks a button, the wrapped handler fires
    RT->>CT: outbox Interaction, the connection loop wakes at once
    CT->>HLT: RemoteEventHandlerInvocation for the element
    CT->>RT: inbox DeliveryReport sent
    HLT->>HEL: route the invocation to the owning handler
    HEL->>HEL: resolve the element, run the real handler
    opt handler changes scene state
        HEL->>HEL: mark the scene dirty
        HLT->>CT: Scene seq 13, see 11.3
        CT->>HLT: Accepted seq 13
    end
    opt handler publishes a topic
        HEL->>AG: topic delivered to the subscribed agent
    end
    Note over CT,RT: no Hub message acknowledges the interaction, the report is local
```

### 11.5 Query about the screen

```mermaid
sequenceDiagram
    participant AG as Agent or app
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    AG->>HEL: display_state or get_display_info
    HEL->>HLT: query through the dial, one query in flight
    HLT->>CT: Query seq 20
    CT->>HLT: Accepted seq 20
    alt query reads no render state, such as list_clients or list_errors
        CT->>HLT: QueryResponse from conn state
    else query reads replica or ImGui state
        CT->>RT: inbox QueryAsked, wake the loop
        RT->>RT: next frame, read the replica and window state
        RT->>CT: outbox Reply
        CT->>HLT: QueryResponse
    end
    HLT->>HEL: response matched as the one query in flight
    HEL-->>AG: result
    Note over HLT: a query that times out retires its dial
```

### 11.6 Display crash

```mermaid
sequenceDiagram
    participant AG as Agent or app
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    participant ND as New Display
    RT->>RT: scene X is the one probation scene, mark X phase paint
    RT->>RT: widgets built, draw data rendered, swap begins
    RT--xRT: native crash inside the render or the swap, the mark is still held
    HLT->>HLT: end of file or send failure, dial ends as display
    Note over HLT: the Hub charges nothing from the failure itself
    Note over ND: the service supervisor restarts the Display
    ND->>ND: bind the socket, recover moves the record into the crashed file, finding X for HubId H
    HLT->>ND: redial after backoff
    ND->>HLT: Ready, protocol 0.9
    HLT->>ND: Connect seq 1
    ND->>HLT: Accepted seq 1
    ND->>HLT: CrashReport, scene X, phase paint, died_pid
    ND->>ND: report left the send buffer, remove X from the crashed file
    HLT->>HLT: count X, first death in 60 s, not yet quarantined
    HLT->>ND: HubManifest seq 2, then Scene X seq 3 and the other live scenes
    ND->>ND: scenes install, one first paint per frame, X gets its probation slot
    Note over ND: the same crash happens again and a newer Display restarts
    HLT->>HLT: second report for X within 60 s, quarantine X in HubDisplay
    HLT->>HEL: scene X status quarantined
    HEL-->>AG: next write on X returns the quarantine record, subscribers get an event
    Note over HLT,ND: the repaint skips X and the Display runs
```
