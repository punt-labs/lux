# Display connection thread: connection management apart from rendering

The Display runs two threads. The **connection thread** owns every socket and
answers the Hub at once, whatever the frame rate. The **render thread** paints
with ImGui and applies what the connection thread hands it. This document says
which thread owns what, how values cross between them, what the Hub is told,
and how the process starts and stops.

Source: `src/punt_lux/display/connection/` (the connection thread),
`display/handoff.py`, `display/arrival_applier.py` and `display/render_loop.py`
(the render thread), `display/display_process.py` (the process).

## 1. Why connections are off the render thread

`hello_imgui` idles a hidden or unchanging window to about 1 frame a second.
The Hub waits 1 s for the dial handshake, for a liveness ping
(`CONNECTION_TIMING.ping_timeout`, `kernel/connection_timing.py`) and for
`GRACE_CONNECT_SECONDS` (`hub/late_display_grace.py`). Sockets served once per
painted frame would miss all three waits at 1 fps. On its own thread,
connection handling does not depend on painting.

Three rules bound the design.

- **The Hub knows nothing about presentation.** It does not know whether a
  window is hidden, minimized or idle, or when anything was painted
  (DES-088, DES-093). Nothing in the wire protocol reports it.
- **The Hub validates; the Display guards only its own process.** The Hub
  checks a scene with the shared wire-model code (`punt_lux.wire.model`) and
  refuses a bad one to the calling agent (DES-039). A scene the Hub accepted
  but the Display cannot install goes to the Display's error log (section 7).
- **Every message the Hub sends is acknowledged once, generically.** The
  acknowledgment means "read, decoded, queued for the renderer", nothing about
  install or paint (section 6).

## 2. Ownership

**Connection thread.** `ConnectionThread` (`connection/connection_thread.py`)
is the only thread that reads or writes a socket. It owns:

- the Unix listener for unconfigured or legacy Hubs and the configured
  mutual TLS listener for loopback or remote Hubs;
- every client socket, its frame reader and its `ClientWriter` (section 4);
- `ClientRegistry` (`connection/client_registry.py`): names, kinds, `HubId`s
  and connect times;
- `PeerIdentity` (`connection/peer_identity.py`) and the identity gates: a
  peer is verified, then identified, then allowed to send content (DES-090
  Invariant 1);
- `FrameAcceptance` (`connection/frame_acceptance.py`): the expected sequence
  number per socket, and the accepts and rejections (section 6);
- `TerminalLinks` (`connection/terminal_links.py`): one `TerminalLink` per Hub,
  each holding the terminal stream that Hub opened and its buffers (section 8).

No module under `display/connection/` imports `imgui_bundle`, `OpenGL`,
`display.replica` or `display.renderers`.

**Render thread.** Everything that needs ImGui, GL or the replica: the scene
replica, the menu replica, widget state, pending interactions, the renderer
factory, the texture cache and its GL upload, window settings, theme, the
screenshot pixel read, and window placement. It never touches a socket, a file
descriptor or the client registry.

**Workers.** `ScreenshotEncoder` (`connection/screenshot_encoder.py`) encodes
each captured frame as a PNG on its own worker thread, then posts the reply
that carries it. Image decoding stays on the render thread (PL-2242).

## 3. The handoff: two queues of typed values

`Inbox` (`connection/inbox.py`) carries values from the connection thread to
the render thread. `Outbox` (`connection/outbox.py`) carries them the other
way. Each wraps an unbounded `queue.SimpleQueue`, so a post never blocks, and
each exposes typed post methods and a `drain()`. `Handoff`
(`display/handoff.py`) is the render thread's end of both queues.

The values are closed unions of frozen dataclasses: `Arrival`
(`connection/arrivals.py`) and `Outbound` (`connection/outbound.py`). The
render thread applies arrivals in `ArrivalApplier` (`display/arrival_applier.py`),
one registered handler per kind; an unknown kind raises `ProgrammerError`. A
value belongs to the thread holding it; the sender does not touch it after
posting.

**Client generations.** The kernel reuses a file descriptor number as soon as
it is closed, so a descriptor cannot name a client across the handoff.
`ClientGeneration` (`connection/client_generation.py`) is a monotonic number
minted at accept and never reused in the process. Every value that names a
client carries a generation. The connection thread keeps a map from
generation to socket and drops an outbound value whose generation has ended,
so one dial's reply never reaches a later dial that reused the descriptor.

**Inbox, connection to render.** Drained at the top of each frame, in arrival
order, before painting.

| Value | Contents |
|-------|----------|
| `SceneArrived` | generation, `HubId`, the decoded scene, arrival time |
| `MenusArrived`, `CallbackMenusArrived`, `ThemeArrived` | `HubId`, the message |
| `ManifestArrived` | `HubId`, scene ids, the Hubs live when the manifest was read |
| `ClientIdentified` | generation, `HubId` |
| `ClientDeparted` | generation, the `HubId` it had |
| `QueryAsked` | generation, a request that needs render state |
| `DeliveryReport` | the outcome of each offered interaction (section 5) |
| `TerminalUp`, `TerminalFrames`, `TerminalDown` | the terminal link's dial, decoded daemon frames, and loss (section 8) |
| `ConnectionsFailed` | the exception that ended the connection loop (section 9) |

Identity checks happen before posting, so the render thread only sees content
from an identified peer, with its `HubId` already resolved.

**Outbox, render to connection.** Drained on every pass of the connection
loop. A `LoopWaker` (`connection/loop_waker.py`, a socketpair) makes the
loop's `select` return when something is posted.

| Value | Contents |
|-------|----------|
| `Reply` | generation, a reply message |
| `Interaction` | key, Hub token, the `RemoteEventHandlerInvocation` |
| Terminal requests | `TerminalWanted`, `TerminalSend`, `TerminalReleased` and the like (`connection/link_requests.py`) |
| `Stop` | shutdown |

**Ordering keeps the manifest sweep consistent.** `ManifestArrived` records
which Hubs were live when the manifest was read. Every earlier
`ClientIdentified`, `ClientDeparted` and `SceneArrived` is earlier in the one
inbox, and the render thread applies the inbox in order, so the sweep runs
against a replica that already reflects them.

## 4. One writer per socket

Only the connection thread writes a client socket, and it never blocks on a
peer. Each socket has a `ClientWriter` (`connection/client_writer.py`): a byte
buffer that `flush` drains as far as the socket takes. A writer whose bytes
have waited `STUCK_AFTER_SECONDS` (1 s) with none leaving severs its client,
because the Hub matches replies by order and a reply it misses ends its dial
(DES-102). A buffer past `BUFFER_LIMIT_BYTES` (32 MiB) is refused. A stuck
peer stalls neither the render thread nor another peer.

## 5. What answers at once, and what waits

Answered by the connection thread from its own state: `ReadyMessage` on
accept; an `AcceptedMessage` for every Hub message (section 6); `PongMessage`
for a ping; `list_clients`, `list_errors` and `list_recent_events`
(`connection/connection_queries.py`); the identify handshake; and every
protocol-level refusal.

Waits for the render thread:

- **Scene install and paint.** The render thread drains the inbox at the top
  of a frame and installs each arrival. A scene that arrives during a frame
  waits for the next one. Nothing reports install or paint to the Hub.
- **Queries that read replica or ImGui state** (`list_scenes`,
  `inspect_scene`, `display_state`, `get_display_info`, window settings,
  theme, frame state, performance). They are answered on the frame after they
  arrive, through the outbox (`connection/render_questions.py`). A
  screen-state query to a Display whose swap is blocked can outlast the Hub's
  query timeout. The caller gets the timeout, the dial stays, and the late reply
  is dropped by its number (DES-177).
- **Screenshots.** The pixels are read before the swap; `ScreenshotEncoder`
  encodes and replies.

**Interaction delivery.** The render thread keeps every pending interaction
as queued or in flight. Each frame it offers the queued ones to the outbox in
order and marks them in flight; an in-flight event is never offered again.
The connection thread reports one outcome per offered event in a
`DeliveryReport` (`connection/delivery_report.py`):

| Outcome | Meaning | Render thread |
|---------|---------|---------------|
| `sent` | every byte left the client's buffer | removes it |
| `dropped` | the event has no Hub token | removes it and compensates the replica |
| `deferred` | no live client declares that token | returns it to queued, in place |
| `refused` | the client's buffer is over its limit | returns it to queued and stops offering that frame |

Once an event for a token is deferred or refused in a pass, every later event
for that token in the pass gets the same outcome, so a Hub that connects
mid-pass never sees a later event before an earlier one. A Hub's departure
does not drop its pending events: they come back deferred and wait for its
redial under the existing expiry.

## 6. Every Hub message is accepted, once, by sequence number

Wire version 0.20 (`PROTOCOL_VERSION`,
`wire/model/messages/lifecycle.py`). The rule covers every message the Hub
sends the Display: scenes, menus, callback menus, theme, the manifest,
`ConnectMessage`, pings and queries.

- **Numbering.** The Hub numbers each frame of a dial 1, 2, 3 in write order
  and writes the number as a top-level `seq` key. A message that fails to
  encode consumes no number.
- **Acceptance.** When the connection thread has read and decoded a whole
  frame, it writes `{"type": "accepted", "seq": N}` before it posts the
  message or answers it. A ping or query is accepted, then answered.
- **Rejection.** `{"type": "rejected", "seq": N, "reason": R}`, with `R` one
  of `too_large`, `undecodable`, `protocol_version` or `out_of_order`
  (`wire/model/messages/acceptance.py`). After `undecodable` the stream stays
  aligned, because the whole body was read. For `too_large` the Display
  discards the body only for an identified Hub and only up to
  `DISCARD_CAP_BYTES` (64 MiB, `wire/model/numbered_frames.py`), as the bytes
  arrive; otherwise it rejects and closes. `protocol_version` and
  `out_of_order` close the connection after the rejection.
- **Not acknowledged.** Messages the Display sends: `ReadyMessage`, pongs,
  query replies and interactions.

**On the Hub.** `AcceptLedger` (`hub/accept_ledger.py`), held by `ReplySink`
(`hub/reply_sink.py`), records each written frame's number, kind and scene id.

| Use | Rule |
|-----|------|
| Proof of delivery | An accept removes the ledger head, which it must name; any other accept is skew (`ReplyOutOfOrderError`). |
| Bound | At most `MAX_UNACCEPTED` (64) entries. A writer waits for room before it takes the dial's socket lock, so the reader that delivers the accept is never blocked by it. |
| A connected but stuck Display | Entries outstanding and `SocketLine.silent_for()` true (no byte either way for `SCENE_WRITE_DEADLINE_SECONDS`) ends the dial as unresponsive. Bytes still moving keep the dial alive, and the clock restarts at the last byte written. |
| A rejection | Removes the named entry and logs an ERROR naming the `seq`, the kind and the reason. |

A hidden window that idles at 1 fps accepts within one pass of the connection
loop, so the stuck rule does not depend on frame rate.

**An old peer.** A 0.20 Hub refuses a 0.19 Display at `ReadyHandshake`
(`hub/ready_handshake.py`), and a 0.19 Hub refuses a 0.20 Display the same way.
Version 0.13 adds the `region_selected` handler bucket and checks the canvas
showing and region revision before dispatch. A 0.12 Display cannot install
that bucket. Version 0.14 adds the side-by-side split, a tree's `filter`, a
text's `elide`, and markdown's `fill`, `sources.hidden` and `sources.base`, which
a 0.13 Display refuses (DES-161). In version 0.15 the reply to `screenshot`
carries the picture instead of a path (DES-163). Version 0.16 adds the
`terminal` connect a Hub uses for its terminal stream (DES-164). Version 0.17
adds a drawing's `marks`, `marked`, `pick_mark` and `picked` (DES-167). Version 0.18
adds a scene's `worth_a_look` and a markdown document's `start_at` (DES-168).
Version 0.19 numbers each query, and its reply echoes the number (DES-177).
Version 0.20 adds a code listing's `start_line` (DES-178).
Nothing is negotiated; update both peers and restart the older one as directed by the
handshake diagnostic. The terminal protocol is unchanged.

## 7. A scene the Display cannot install

The Display decodes with the shared codecs and installs. It keeps one guard:
`ArrivalApplier` catches an exception from a scene install, logs it at ERROR
and records it in `DisplayLog` with the context `scene:<id>`, which `error_ls`
reads. No agent input ends the Display (DES-043). The Hub is told nothing; its
copy stays as the agent submitted it, and the next scene for that id replaces
the Display's.

Crash attribution stays on the Hub (DES-085, DES-102): a death charges the
scenes among the dial's unaccepted frames (`AcceptLedger.scene_ids()`,
`hub/death_charger.py`), and the Hub's isolation mode narrows them.

## 8. Terminal daemon connection

The Display reaches each terminal daemon through that daemon's own Hub. The Hub
opens a second connection with a `terminal` connect (`hub/terminal_tunnel.py`);
once it passes the identity gates, `ConnectionLoop` stops reading it as a client
and hands the socket to that Hub's `TerminalLink`. The Display dials nothing. The
link is split across the threads.

- `TerminalLink` (connection thread): takes the offered stream on demand, reads
  the daemon's frames, writes input, and reports a missing or lost stream by Hub.
- `PoolLink` (`display/terminal/pool_link.py`, render thread): tracks whether
  the link is wanted and up, and posts the render thread's requests.

Decoded daemon frames arrive as `TerminalFrames`; keystrokes, attach and close
leave as terminal requests in the outbox. When no terminal element remains,
the render thread releases the link and the connection thread flushes queued
input and closes the socket. The terminal sessions' screen state stays on the
render thread.

## 9. Locks, waking, start and stop

**No shared mutable state except the queues and `DisplayLog`.** Each object
above belongs to one thread. `DisplayLog` has a leaf lock, never held while
waiting for anything. Neither thread blocks on the other: posts never block,
the connection thread blocks only in `select` with a timeout, and the render
thread blocks only in GL and the event wait. Both threads share the GIL, so
"at once" means within the longest native ImGui call.

**Waking the render loop.** When the first value lands in an empty inbox, the
connection thread calls `WakeGate.wake()` (`connection/wake_gate.py`), which
calls `glfwPostEmptyEvent` through `GlfwLibrary.post_empty_event`
(`display/glfw_loader.py`). The gate is closed at construction and opened in
`ProcessLifecycle` (`display/process_lifecycle.py`) once GLFW is initialised;
a wake on a closed gate does nothing. The wake is best effort: if it is lost,
the next frame still drains the inbox.

**Start.** `DisplayProcess.run` (`display/display_process.py`) binds the
socket (`SocketBinder`; a live Display already owning it makes this return at
once, DES-037), writes the pid file, starts the connection thread, arms the
startup deadline and runs the render loop. So:

- `ReadyMessage` means "this process is listening", not "a window exists".
- Messages that arrive before the window are accepted and queued; the first
  frame drains them.
- `StartupDeadline` (`connection/startup_deadline.py`) bounds a window that
  never opens: if the window is not up within `STARTUP_DEADLINE_SECONDS`
  (90 s), it logs an ERROR, unlinks the socket path, removes the pid file and
  exits the process with status 1. 90 s is above the roughly 50 s macOS cold
  start that `LateDisplayGrace` covers.

**Stop.** `ConnectionThread.stop()` sets its stopped flag, posts `Stop`, wakes
the loop and joins for `STOP_JOIN_SECONDS` (3 s). On its way out the thread
closes its clients, the cross-host listener and the terminal links. The socket
path is then unlinked and the pid file removed. The connection thread is a
daemon thread, so a wedged one never keeps the process alive.

**A connection-thread failure ends the Display.** An unexpected exception in
the loop is logged, posts `ConnectionsFailed`, and ends the thread. The render
thread then closes the window, so a Display that cannot hear its Hub exits
and is restarted (DES-093) instead of staying deaf.

**Cross-host cadence.** `accept_pending` runs once per connection-loop pass.
The pending set stays bounded by `_MAX_PENDING` (64) and the 5 s handshake
budget (DES-090).

## 10. Tests

- `tests/display/test_connection_independent_of_frames.py`: with a render
  driver ticking once a second, a probe gets `Ready`, `Accepted` and `Pong`
  within 100 ms, and several queued dials are all served.
- `tests/display/test_accepted_on_read.py`: an accept arrives on read, before
  the renderer runs.
- `tests/display/connection/test_connection_thread.py`,
  `test_frame_acceptance.py`, `test_wake_gate.py`, `test_startup_deadline.py`:
  the thread's loop and stop, acceptance and rejection, the wake gate, and the
  startup deadline.
- `tests/wire/model/messages/test_acceptance.py`: the accept and reject
  messages' wire form.

The Xvfb demo stack paints 25 fps and cannot reproduce a 1 fps window; these
tests stand in for it.

## 11. Sequence diagrams

The Hub event loop hosts MCP and REST. The Hub link threads are the
replicator, the reader of the Display dial, and the keepalive. A message with
`seq` is a Hub-to-Display frame.

### 11.1 Connect

```mermaid
sequenceDiagram
    participant HEL as Hub event loop
    participant HLT as Hub link threads
    participant CT as Display connection thread
    participant RT as Display render thread
    Note over RT: window hidden, idling near 1 fps
    HEL->>HLT: start replicator and keepalive
    HLT->>CT: dial selected endpoint (mTLS or legacy Unix)
    CT->>HLT: Ready, protocol 0.20
    HLT->>CT: Connect seq 1, kind hub, HubId, protocol 0.20
    CT->>HLT: Accepted seq 1
    CT->>CT: identify the peer, check identity gates
    CT->>RT: inbox ClientIdentified, wake the loop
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
    HLT->>CT: Ping seq 9, ts t
    CT->>HLT: Accepted seq 9
    CT->>HLT: Pong, ts t
    HLT->>HEL: display connected
    Note over RT: the render thread is not involved and may be idling
    alt no Accepted and no byte for 1 s while a message is outstanding
        HLT->>HLT: end the dial as unresponsive
        HLT->>CT: redial with a one second handshake wait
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
    HEL->>HEL: SubmissionGate, element validate, duplicate ids, depth
    alt scene is invalid
        HEL-->>AG: rejected, names each bad element id and field
    else scene is valid
        HEL->>HEL: store in HubDisplay, mark dirty
        HEL-->>AG: ok, no wait for the Display
        HLT->>CT: Scene seq 12
        CT->>CT: read the frame and decode it
        CT->>HLT: Accepted seq 12
        CT->>RT: inbox SceneArrived, wake the loop if it was empty
        RT->>RT: top of next frame, drain the inbox, install, paint, swap
        opt install raises
            RT->>RT: error to DisplayLog and lux.log
            Note over RT,HLT: nothing is sent to the Hub
        end
    end
```

### 11.4 User click

```mermaid
sequenceDiagram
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
        HLT->>CT: Scene seq 13, see 11.3
        CT->>HLT: Accepted seq 13
    end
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
        CT->>HLT: QueryResponse from connection-thread state
    else query reads replica or ImGui state
        CT->>RT: inbox QueryAsked, wake the loop
        RT->>CT: outbox Reply, at the next frame
        CT->>HLT: QueryResponse
    end
    HLT->>HEL: response matched by the number of the query in flight
    HEL-->>AG: result
```

## ADRs

DES-002 (the socket transport; its "once per frame, no threads" is replaced
by this design), DES-034, DES-037, DES-039, DES-043, DES-068, DES-085,
DES-088, DES-090, DES-093, DES-102.
