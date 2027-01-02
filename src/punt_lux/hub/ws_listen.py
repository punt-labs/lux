"""luxd's persistent WebSocket listen leg — the Hub's push side of the pickup matrix.

A daemon holds one WebSocket to luxd and receives, live, both the pub-sub events it
subscribed to and the menu-callback clicks routed to its session.
:class:`HubListenSession` is one such connection; the ``/ws`` route that builds
one per client lives in :mod:`punt_lux.hub.ws_transport`.

The session is the bridge between two worlds. Hub-side, ``publish`` and a menu
click run on arbitrary threads (an MCP tool thread, the click-dispatch thread);
the WebSocket lives on the server's event loop. So the pub-sub writer and the
:class:`~punt_lux.hub.callback_ports.CallbackListener` wake both hop onto
the loop with ``call_soon_threadsafe`` and enqueue a frame the write task drains.
Taking the listener slot and binding the writer run under the Hub store's write
lock, nesting the client registry's own lock inside it exactly as
``ClientLifecycle.arrive`` does — so a same-identity reconnect can never
land inside a departure cascade's registry-removal-to-cascade-tail span and
have its fresh listener and writer wiped out by the stale cascade's tail.

The connection is keyed by an identity-derived id, so successive sessions of one
identity share it, and the session occupying the listener slot is the connection's
ownership token: state installed here is released only by the session that
installed it, compared by object identity. Connection-bound state (the writer, the
listener, its callbacks, the subscriptions) goes on disconnect; the session, its
lease, and its callback hold persist so a reconnect within the lease drains the
buffered clicks.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar, Self, final

from pydantic import ValidationError
from starlette.websockets import WebSocket, WebSocketDisconnect

from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.inbox_registry import registry
from punt_lux.hub.outbound_frames import OutboundFrames
from punt_lux.hub.scene_outbox import SceneOutbox
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.local_host import LocalHost
from punt_lux.kernel.peer_text import PeerText
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.model.messages.listen import (
    ClientFrames,
    EventFrame,
    RenewFrame,
    ServerFrame,
    SubscribeFrame,
)

if TYPE_CHECKING:
    from punt_lux.hub.call_entry import SessionTicket
    from punt_lux.hub.callback_hold import CallbackRouter
    from punt_lux.hub.client_calls import ClientCalls, PendingCall
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub
    from punt_lux.hub.room_delivery import DeferredFrame
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.listen import ClientFrame
    from punt_lux.wire.model.messages.observer import ObserverMessage
    from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved

logger = logging.getLogger(__name__)

__all__ = ["HubListenSession", "ListenPorts"]

# A client that sends a frame the wire does not define is closed as a protocol
# violation (1002) rather than left to bubble into a 1011 server error.
_PROTOCOL_ERROR = 1002
# A frame larger than the leg accepts is closed as too big (1009), before it is parsed.
_MESSAGE_TOO_BIG = 1009


@dataclass(frozen=True, slots=True)
class ListenPorts:
    """The shared Hub services behind one listener transport."""

    hub: Hub
    lifecycle: ClientLifecycle
    router: CallbackRouter
    calls: ClientCalls


@dataclass(frozen=True, slots=True)
class _PatchKey:
    """A listener-local credential for one showing of a launched window."""

    frame: str
    generation: FrameGeneration
    key: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)

    def accepts(self, frame: str, generation: FrameGeneration, key: str) -> bool:
        return (
            self.frame == frame
            and self.generation == generation
            and key.isascii()
            and secrets.compare_digest(self.key, key)
        )


@final
class HubListenSession:
    """One persistent connection: its identity, its outbound queue, and its bridges.

    Implements the :class:`~punt_lux.hub.callback_hold.CallbackListener`
    ``wake`` so a routed click pushes at once, and exposes ``deliver_event`` as this
    connection's Hub pub-sub writer. Both hop onto the loop and enqueue a frame.
    """

    INBOX: ClassVar[str] = "lux.mcp-inbox"
    NOTIFY: ClassVar[str] = "lux.mcp-inbox.notify"
    SCENES: ClassVar[str] = "lux.mcp-inbox.scenes"
    _notice: InboxNotice | None
    _scenes: SceneOutbox
    _ws: WebSocket
    # Where the socket came from, read once at accept: the connection never moves.
    _client_host: ClientHost
    _conn: ConnectionId
    _identity: ClientIdentity
    _protocol: str | None  # Ordinary applet sockets have no MCP subprotocol.
    _hub: Hub
    _lifecycle: ClientLifecycle
    _router: CallbackRouter
    _calls: ClientCalls
    _ticket: SessionTicket
    _files_session: str
    _patches: dict[str, _PatchKey]
    _outbound: asyncio.Queue[ServerFrame | InboxNotice | DeferredFrame]
    _loop: asyncio.AbstractEventLoop
    __slots__ = (
        "_calls",
        "_client_host",
        "_conn",
        "_files_session",
        "_hub",
        "_identity",
        "_lifecycle",
        "_loop",
        "_notice",
        "_outbound",
        "_patches",
        "_protocol",
        "_router",
        "_scenes",
        "_ticket",
        "_ws",
    )

    def __new__(
        cls,
        ws: WebSocket,
        conn: ConnectionId,
        identity: ClientIdentity,
        ports: ListenPorts,
    ) -> Self:
        """Bind the listen session to its registry and connection state."""
        self = super().__new__(cls)
        self._ws = ws
        self._client_host = ClientHost.of_connection(ws)
        self._conn = conn
        self._identity = identity
        self._protocol = None
        self._hub = ports.hub
        self._lifecycle = ports.lifecycle
        self._router = ports.router
        self._calls = ports.calls
        self._ticket = ports.calls.open_session()
        self._files_session = ""
        self._patches = {}
        self._outbound = asyncio.Queue()
        self._notice = None
        self._scenes = SceneOutbox()
        self._loop = asyncio.get_running_loop()
        return self

    @property
    def accompanies_inbox(self) -> bool:
        """Whether an MCP subprotocol was negotiated: the session may have an inbox."""
        return self._protocol is not None

    async def _accept(self) -> None:
        """Negotiate scene and inbox delivery before attaching the listener."""
        if self._identity.kind == "mcp-session":
            offered = self._ws.scope.get("subprotocols", ())
            self._protocol = next(
                (p for p in (self.SCENES, self.NOTIFY, self.INBOX) if p in offered),
                None,
            )
        if self._protocol in (self.NOTIFY, self.SCENES):
            self._notice = InboxNotice(self._outbound)
        if self._protocol:
            await self._ws.accept(subprotocol=self._protocol)
        else:
            await self._ws.accept()

    async def run(self) -> None:
        """Accept the connection, wire its bridges, and pump until it disconnects.

        Everything from the first piece of registered state onward is inside the
        teardown's guard. A client that goes away between the accept and the
        handshake write needs it: otherwise the Hub would hold a listener for a
        connection nothing can reach, and admit a menu callback from it, because
        holding a listener is exactly what the registration gate checks for.

        The prologue runs as one uninterrupted stretch between the accept and the
        handshake write, so no other loop-side step can land inside it. Recording
        the identity and taking the listener slot are one registry call for the
        same reason at thread scope: nothing may observe this session identified
        but unreachable, or holding the slot but anonymous.

        The bar is re-pushed by the attach itself when taking the slot clears the
        previous occupant's entries (a user clicking a cleared entry would
        discover the fault, not repair it), and when an agent attaches: it is
        listed with no entries.
        """
        await self._accept()
        self._loop = asyncio.get_running_loop()
        try:
            if not self._attach_and_register_writer():
                await self._ws.close(code=1008, reason="Provider unavailable")
                return
            ready = self._lifecycle.ready_frame(self._conn)
            if self._files_session:
                ready = ready.model_copy(update={"files_session": self._files_session})
            await self._ws.send_text(ready.model_dump_json())
            self._drain_callbacks()  # push clicks buffered before this (re)connect
            await self._pump()
        finally:
            self._teardown()

    def _attach_and_register_writer(self) -> bool:
        """Take the slot and bind the writer, together (module docstring).

        The attach itself marks the menus and binds the Hub's one shared menu sink
        for an agent that newly appears, so nothing here is bound per attach.
        """
        requested = self._requests_files()
        with self._lifecycle.exclusive():
            if self._displaces_files(requested=requested):
                return False
            self._lifecycle.attach(self._conn, self._identity, self, self._client_host)
            if requested and not self._register_files():
                return False
            # Paired MCP callers subscribe via topic_subscribe. Its inbox owns
            # the writer; the socket supplies the live leg for owned frames.
            if not self._protocol:
                self._hub.register_writer(self._conn, self.deliver_event)
            if self._notice is not None:
                registry.watch(self._conn, self._notice)
            return True

    def _requests_files(self) -> bool:
        """Only an explicitly requesting local app may offer maintenance."""
        return (
            self._client_host.address in ("127.0.0.1", "::1")
            and self._identity.kind == "app"
            and self._identity.host == LocalHost.name()
            and self._ws.headers.get("X-Lux-Files-Provider") == "1"
        )

    def _displaces_files(self, *, requested: bool) -> bool:
        """Under the lifecycle lock, protect the provider even from its namesake."""
        return any(
            key.service == "files.maintenance" and (requested or owner == self._conn)
            for key, owner in self._lifecycle.services()
        )

    def _register_files(self) -> bool:
        """Issue the socket credential only after acquiring the service slot."""
        status = self._lifecycle.register_service(
            self._conn, "files.maintenance", self._client_host
        )
        if status != "registered":
            return False
        self._files_session = secrets.token_urlsafe(32)
        return True

    def authenticates_files(self, owner: ConnectionId, token: str) -> bool:
        """Prove this call comes from the current local maintenance socket."""
        return (
            owner == self._conn
            and not self._ticket.ended
            and bool(self._files_session)
            and token.isascii()
            and secrets.compare_digest(self._files_session, token)
        )

    async def _pump(self) -> None:
        """Run until the peer goes away or the writer can no longer send.

        A writer that has ended leaves nothing to deliver requests, so the session
        ends with it; otherwise a blocked reader would keep the session open and
        every relayed call would wait out its deadline instead of ending lost.
        """
        writer = asyncio.create_task(self._write_loop())
        reader = asyncio.create_task(self._read_loop())
        try:
            await asyncio.wait({writer, reader}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (writer, reader):
                task.cancel()
            for task in (writer, reader):
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    def scene_changed(self, notice: SceneNotice | SceneRemoved) -> None:
        """Serialize store transitions independently of inbox revisions and wake."""
        if notice.kind == "scene_removed":
            self._patches.pop(notice.scene_id, None)
        if self._protocol == self.SCENES and self._scenes.offer(notice):
            try:
                self._loop.call_soon_threadsafe(self._outbound.put_nowait, notice)
            except RuntimeError:
                logger.debug("Scene listener loop already closed")

    def grant_patch(self, scene: str, frame: str, generation: FrameGeneration) -> str:
        """Record the successful user launch under the Hub's store lock."""
        if self._ticket.ended:
            return ""
        grant = _PatchKey(frame, generation)
        self._patches[scene] = grant
        return grant.key

    def accepts_patch(
        self, scene: str, frame: str, generation: FrameGeneration, key: str
    ) -> bool:
        """Require the original socket and the exact showing it launched."""
        grant = self._patches.get(scene)
        return (
            not self._ticket.ended
            and grant is not None
            and grant.accepts(frame, generation, key)
        )

    def wake(self) -> None:
        """CallbackListener: a click was routed to this session — schedule a drain."""
        self._loop.call_soon_threadsafe(self._drain_callbacks)

    def deliver_event(self, message: ObserverMessage) -> bool:
        """Hub pub-sub writer: enqueue a subscribed topic's event onto the loop.

        Runs on the publisher's thread, so it hops to the loop rather than touching
        the WebSocket or the asyncio queue directly. Reject stale and unadmitted
        messages before enqueueing; the writer rechecks before sending.
        """
        if self._ticket.ended:
            return False
        if message.visit is None and self._hub.requires_visit(
            self._conn, Topic(message.topic)
        ):
            return False
        frame = EventFrame(topic=message.topic, payload=dict(message.payload))
        visit = self._hub.delivery(self._conn, message)
        if message.visit is not None and (not visit or visit.stamp != message.visit):
            return False
        self._loop.call_soon_threadsafe(
            self._outbound.put_nowait, visit.defer(frame) if visit else frame
        )
        return True

    def end_calls(self) -> None:
        """Retire this session's push writer and calls on displacement.

        The lifecycle invokes this under the store lock when a new listener
        takes the slot. An inbox listener needs the writer free before ready,
        even when the displaced socket is still unwinding its read loop.
        """
        if self._notice is not None:
            registry.unwatch(self._conn, self._notice)
        self._patches.clear()
        self._hub.release_writer(self._conn, self.deliver_event)
        self._calls.end_session(self._ticket)

    def relay(
        self,
        service: str,
        operation: str,
        payload: dict[str, object],
        *,
        origin: str = "",  # the asking terminal's session id; empty for none
    ) -> PendingCall:
        """Send a typed request to this session's client and return the call to await.

        Runs on the caller's thread, so the frame hops to the loop as
        ``deliver_event`` does. The call is entered before the frame is queued, so
        a reply cannot arrive for a call the table does not know.

        Raises:
            ProviderBusyError: If the session already has its limit of calls
                pending; nothing is sent.
        """
        call = self._calls.enter(self._ticket, service, operation, payload)
        self._loop.call_soon_threadsafe(
            self._outbound.put_nowait, call.frame.from_terminal(origin)
        )
        return call

    async def _read_loop(self) -> None:
        """Apply inbound frames until the client disconnects; any frame renews.

        A frame the wire does not define is a protocol violation, not a server
        fault: the connection is closed cleanly (1002), not with a 1011 error that
        would mislog a misbehaving client as a server bug.
        """
        while True:
            try:
                raw = await self._ws.receive_text()
            except WebSocketDisconnect:
                return
            # Departure ends the ticket under this same lock. A paired
            # listener must never renew a retired MCP inbox. Ordinary SDK
            # listeners keep their established revival behavior.
            with self._lifecycle.exclusive():
                if self._protocol and self._ticket.ended:
                    break
                self._lifecycle.identify(self._conn, self._identity, self._client_host)
            if not await self._consume(raw):
                return
        await self._ws.close(code=1008, reason="Lux session expired")

    async def _consume(self, raw: str) -> bool:
        """Apply one client frame, closing on oversized or misrouted input."""
        size = len(raw.encode())
        if size > self._calls.MAX_FRAME_BYTES:
            logger.info("listen client sent an oversized frame; closing")
            await self._ws.close(code=_MESSAGE_TOO_BIG)
            return False
        try:
            frame = ClientFrames.validate_json(raw)
        except ValidationError as error:
            logger.info(
                "listen client sent a malformed frame; closing (fields: %s)",
                self._failed_fields(error),
            )
            await self._ws.close(code=_PROTOCOL_ERROR)
            return False
        if isinstance(frame, RenewFrame):
            return await self._renew(frame)
        if self._protocol and isinstance(frame, SubscribeFrame):
            await self._ws.close(code=_PROTOCOL_ERROR)
            return False
        self._apply(frame, size)
        return True

    async def _renew(self, frame: RenewFrame) -> bool:
        """Receipt renewed the lease. Only notice clients can request a reply."""
        if self._notice is None or frame.checkpoint is None:
            return True
        if self._outbound.qsize() >= 32:
            await self._ws.close(code=1008, reason="Lux writer busy")
            return False
        registry.checkpoint(self._conn, self._notice, frame.checkpoint)
        return True

    @staticmethod
    def _failed_fields(error: ValidationError) -> str:
        """Name the fields that failed and why, never the values the peer sent.

        Each entry is a location and pydantic's fixed error code. A frame that is
        not JSON, or names an unknown kind, has no location and reads ``<frame>``.
        """
        found = {
            f"{'.'.join(map(str, detail['loc'])) or '<frame>'}:{detail['type']}"
            for detail in error.errors()
        }
        return PeerText(", ".join(sorted(found))).logged()

    def _apply(self, frame: ClientFrame, size: int) -> None:
        """Apply a subscription, a relayed answer or an end acknowledgement."""
        if frame.kind == "subscribe":
            self._subscribe(frame)
        elif frame.kind == "reply":
            self._calls.reply(self._ticket, frame, size)
        elif frame.kind == "refusal":
            self._calls.refuse(self._ticket, frame)
        elif frame.kind == "end_ack":
            self._lifecycle.apply_ack(self._conn, frame)

    def _subscribe(self, frame: SubscribeFrame) -> None:
        """Keep late subscriptions off a replacement socket."""
        with self._lifecycle.exclusive():
            if self._ticket.ended or not self._hub.writer_is_current(
                self._conn, self.deliver_event
            ):
                return
            for topic in frame.topics:
                self._hub.listen(
                    self._conn,
                    Topic(topic),
                    self._client_host,
                    self._ws.headers,
                    files_session=self._files_session,
                )

    async def _write_loop(self) -> None:
        """Drain the outbound queue to the socket until the peer or a cancel ends it.

        A send to a peer that is already going away raises (a ``WebSocketDisconnect``
        or, once starlette has seen the close, a ``RuntimeError``); that is a normal
        end of the connection, not a server error, so it ends the loop cleanly rather
        than propagating out of ``run`` and turning a routine disconnect into a fault.
        """
        live = OutboundFrames(self._conn, self._calls, self._ticket)
        while True:
            frame = live.resolve(await self._outbound.get())
            if frame is None:
                continue
            try:
                if frame.kind in ("scene", "scene_removed"):
                    await self._write_scenes()
                else:
                    await self._ws.send_text(frame.model_dump_json())
            except (WebSocketDisconnect, RuntimeError):
                return

    async def _write_scenes(self) -> None:
        """Send the latest batch only while this socket still owns the session."""
        for notice in self._scenes.take():
            if self._ticket.ended:
                return
            await self._ws.send_text(notice.model_dump_json())

    def _drain_callbacks(self) -> None:
        """Take this session's held invocations and enqueue one frame each.

        Runs on the loop thread (direct on connect, scheduled by ``wake`` after);
        ``take`` clears the hold, so each click is delivered once.
        """
        for item in self._router.drain(self._conn):
            self._outbound.put_nowait(item.frame())

    def _teardown(self) -> None:
        """Release what belongs to this session, by identity, and nothing else.

        One connection is shared by successive sessions of one identity: an old
        session dying and a new one reconnecting after its backoff address the same
        slot, and the old one may still be suspended here, awaiting its cancelled
        writer, long after its successor has completed an entire connect. So every
        removal compares first, and each piece of state is compared against the
        thing that owns it.

        The listener slot and its callbacks belong to *whoever holds the slot*, so
        they go only while ``self`` still does — the compare that keeps a
        superseded session from taking its successor's leg and entries, damage that
        would never heal because the successor keeps renewing its lease and goes on
        believing it is push-reachable while owning nothing. The two are released
        as one operation, because a callback whose listener has already gone is
        observable from the threads that route clicks and register entries.

        The writer and the subscriptions belong to *this session*: they are its own
        ``deliver_event``, so they are released on every path — including the one
        where a successor took the slot, and the one where the lease lapsed and the
        sweep took the session out from under a socket that lingered. Skipping them
        there left a dead session's ``deliver_event`` subscribed, and nothing could
        withdraw it — ``unsubscribe`` resolves the connection's *current* writer,
        which by then is the successor's — so every publish on the topic went on
        filling an outbound queue no write task drains, pinning the session and its
        socket for the life of the process.

        The lifecycle step marks the bar whenever entries stopped being
        deliverable, and leaves it alone in the stale case, where a successor's
        entries are live. The
        session, its identity, its lease, and its hold survive: a reconnect within
        the lease drains the clicks buffered across the gap and re-registers from
        ``on_connect``, so a transient drop heals itself while a process that is
        gone stays gone.

        This method must contain no ``await``. With no suspension point the detach
        (which marks) and the release are one uninterrupted loop run, so no reconnect
        can interleave among them. Adding an ``await`` here reopens that window and
        invalidates the model this design was checked against.
        """
        self._lifecycle.detach(self._conn, self)
        self.end_calls()
