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

**Owners after the move.** There is no supervisor class that forwards to
the old ones. `ConnectionThread` is the thread object and itself constructs
and owns `SocketListener` (accept, client set, remove), `ClientReader`,
`ClientRegistry` and the per-socket write buffers. `ClientSender` is
replaced by those write buffers (a `ClientWriter` per socket), because its
frame-deadline logic exists only to protect the render thread.
`IdentityGuard` and the identify half of `HubReconciliation` run on conn.
`RenderLoop` holds one `ConnectionThread` and uses only its `inbox` and
`outbox` properties (3.2).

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
thread. `Outbox` has `post_reply`, `post_acks`, `post_interaction`, ... for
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
owner records, `reassign_scenes_of`, held acks, pending interactions, and
`AddressRendering.note_connection`, which takes `str(generation)`); the
orphan sentinel `_ORPHAN_FD = -1` becomes a reserved generation. The
connection thread keeps `generation -> socket` and drops any outbound value
whose generation is no longer in that map.

This closes a defect the old code has latent and this split would make real.
`ClientSender.hold_ack` keys by socket and `release_acks` checks
`is_client(sock)`. A queue of `(fd, scene_id)` could deliver one dial's ack
to a new dial that reused the fd; the Hub's `ReplySink._deliver_ack`
(`hub/reply_sink.py`) raises `ReplyOutOfOrderError` for an ack nobody is owed
and retires that new dial. With generations, a stale ack finds no live
generation and is discarded.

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
| `DeliveryReport` | event keys that were sent, deferred, dropped or refused (3.7) | the return value of `InteractionDelivery.deliver` |
| `TerminalFrames` | decoded daemon frames for the replicas | `RemoteSessionPool.pump` receive loop |

Identity checks (items 5 and 6) happen on conn before posting, so the
render thread only ever sees content from an identified fd, with its `HubId`
already resolved. That keeps DES-090 Invariant 1 (verify, then identify, then
content) unchanged and in one thread.

**Outbox, render to connection.** Drained by the connection thread on every
loop pass. Contents:

| Value | Contents | Replaces |
|-------|----------|----------|
| `Reply` | `generation`, a reply message (query response, introspect response) | `ClientSender.reply_to_client` from query handlers |
| `AckBatch` | `(generation, scene_id)` pairs, in install order | `ClientSender.release_acks` |
| `Interaction` | `key`, `hub_token`, the `RemoteEventHandlerInvocation` | `ClientSender.send_to_client` |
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
  thread installs arrivals at the top of frame N, holds
  `(generation, scene_id)`, and posts one `AckBatch` from
  `FrameTurn.after_swap` once the swap completed. The connection thread
  writes it, to the live client of that generation, or discards it if that
  generation has ended. A scene that arrives while frame N is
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
the handshake, pong and every connection duty are unaffected. That is the
difference from `ConnectionsFailed` (section 5), which is not best effort:
if the wake is lost, the next frame still drains the inbox, but if the
connection thread dies, nothing else will notice, so that failure is posted
and acted on.

`GlfwLibrary` gets `post_empty_event()`. It is constructed on the render
thread in `_on_post_init`, after GLFW is initialised, and conn is handed only
the bound method. It is null-safe: a stopped flag, set at the start of
`stop()` before the window is torn down, makes it return without calling GLFW,
so it is never called after `glfwTerminate` or window destruction.

Assumptions to prove in the first commit, against a **real idle
`hello_imgui` window**, not Xvfb at 25 fps: a test starts `immapp.run` with
`DisplaySetup.parameters()` overridden to `fps_idling.fps_idle = 1.0`
(`RenderLoop.run` takes an optional parameters factory for this), with
nothing to paint, then checks that (a) a Python thread's counter advances
while `run()` idles, so `immapp.run` releases the GIL; and (b) the thread
calling `post_empty_event()` makes the next `show_gui` callback run within
100 ms instead of about 1 s. The existing `BrowserOpener` thread and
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
| `RenderLoop._handle_scene` (`hub_of(sock)`, `sock.fileno()`, `hold_ack(sock, id)`) | socket, registry | `SceneArrived(generation, hub, scene, arrived_at)`; the held ack is `(generation, scene_id)` |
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

## 4. Locks and shared state

Design rule: **no object is touched by both threads, except the two queues
and `DisplayLog`.** Because ownership is by thread, there is nothing to lock.

| Object | Owner | Other thread's access |
|--------|-------|-----------------------|
| Listening sockets, client sockets, `SocketListener`, `ClientReader`, write buffers, `ClientRegistry`, `WantWriteState`, `PeerIdentity`, `ContentGate`, the generation counter and `generation -> socket` map, `TerminalLink` | conn | none |
| `SceneReplica`, `MenuReplica`, `AddressRendering`, `WidgetStateStore`, `PendingInteractions`, held acks, `FrameTurn`'s `FrameTiming` (scene arrival to swap), `TerminalReplicas`, `ContentInstaller`, `ManifestSweep`, `TextureCache`, `WindowSettings` | render | none |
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
- **Start.** The connection thread starts in `RenderLoop._on_post_init`,
  after the GL context exists. `ReadyMessage` therefore still means "a window
  exists", as it does now. Between `listen` in `setup()` and the thread's
  first read, the kernel queues incoming dials in the listen backlog (128)
  and completes their connect, so a Hub's `connect` succeeds and its
  `ReadyMessage` wait runs against the thread's first pass. A slow window
  creation (the macOS cold-start stall that `LateDisplayGrace` covers) still
  delays `Ready`, as today. Starting at `setup` instead would let
  `ensure()` return before any window exists; open question Q1.
- **Stop.** The connection thread is a daemon thread, so a wedged thread
  can never keep the process alive. `RenderLoop._on_exit` calls
  `connection_thread.stop()`: set the stopped flag, post `Stop`, wake the
  loop, join with a 3 s bound (the bound `hub/liveness.py` uses). The
  thread closes clients, the cross-host listener and the terminal link on
  its way out. If the join times out, `_on_exit` logs it and closes the
  listening fd itself from the main thread. In every case, `_on_exit` then
  unlinks the socket path and removes the pid file. Unlinking while a wedged
  thread may still hold the listen fd is safe: DES-037's bind is
  self-arbitrating (probe, clean stale, atomic `bind`), so the next Display
  binds a fresh path regardless of the old inode, and the old process is
  about to exit.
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
3. **One peer stalled, another served.** Peer A never reads and its buffer
   is full. While A's replies are pending, the connection thread keeps
   answering peer B's `Ping` and `list_clients` inside 100 ms (measured per
   request, throughout A's stall), `FrameTurn.run` completes within one frame
   budget, `Outbox.post_*` returns at once, and A is severed at its deadline.
4. **Single writer, no interleaving.** The render side posts 1000 replies and
   acks across 8 clients while the connection thread pongs; every client's
   `FrameReader` decodes every frame (no torn bytes) and acks keep install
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
   mid-send; the socket path is unlinked only after the thread exits; a
   second `RenderLoop` can bind the path immediately (DES-037).
9. **Cross-host.** The existing `CrossHostPump` stand-in test runs against
   the thread; `accept_pending` is called once per pass and a promoted
   socket reaches the content gate unidentified (Invariant 1).
10. **Failure.** A `ProgrammerError` in the loop posts `ConnectionsFailed`
    and ends the window.
11. **Inbox ordering across kinds.** Conn reads a scene, a Hub's
    departure, and a manifest in that order; render sees them in that order,
    and the sweep runs against a replica that already reflects the
    departure. A manifest whose `live_hubs` names a Hub that departs right
    after it is applied as the old code did.
12. **File descriptor reuse.** Client A is accepted (generation g1, fd n),
    a scene is installed and its ack held, A disconnects, client B is
    accepted and reuses fd n (generation g2). The held ack for g1 is
    released: B receives nothing, and a stale `AckBatch` for g1 is discarded
    by conn. An unowed ack reaching B would make the Hub's `ReplySink`
    retire it, so a Hub-side probe in the test asserts B's dial stays open.
    Same for a `Reply` and an `Interaction` addressed to g1.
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
  touches a socket, an fd or the client registry.
- Every client is named across the handoff by a monotonic
  `ClientGeneration` minted at accept, never by an fd, so a reused fd cannot
  receive another dial's ack (the Hub retires a dial that gets an unowed
  ack). The connection thread discards values for ended generations.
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
