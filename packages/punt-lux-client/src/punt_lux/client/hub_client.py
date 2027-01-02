"""The persistent hub client — connect-and-listen over luxd's WebSocket leg.

:class:`LuxHubClient` is the library surface a daemon uses to hold one live
connection to luxd: it subscribes to pub-sub topics and receives, in a blocking
receive loop, both those topics' events and the menu-callback clicks routed to its
session, dispatching each to an app handler. It carries the same
:class:`~punt_lux.wire.model.client_identity.ClientIdentity` a
:class:`~punt_lux.client.facade.LuxClient` uses, so the daemon's scene pushes
(over REST) and its listen stream (over this WebSocket) resolve to one connection —
a callback the daemon registers over REST is delivered here.

The receive loop renews the lease on every contact and reconnects on a dropped
connection, re-declaring identity and re-subscribing, so a transient network gap is
invisible to the app: the Hub buffers the clicks it missed and drains them on
reconnect. Re-subscribing restores the topic set, but not an app's
REST/MCP-registered callbacks — those live on the session's lease, which lapses
during a long gap. An app re-establishes them in the optional ``on_connect``
callback, which :class:`LuxHubClient` invokes after every handshake — first
connect and every reconnect — so the register-fresh work runs at the layer that
owns reconnects rather than in an outer loop the internal reconnect never re-runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from typing import TYPE_CHECKING, Self, final

import websockets

from punt_lux.client.end_server import END_SERVICE, EndServer
from punt_lux.client.request_server import RequestHandler, RequestServer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.messages.listen import (
    CallbackFrame,
    EventFrame,
    ReadyFrame,
    RenewFrame,
    ServerFrames,
    SubscribeFrame,
)
from punt_lux.wire.model.messages.relay_frames import RequestFrame

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from websockets.asyncio.client import ClientConnection

    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.terminal_origin import TerminalOrigin

logger = logging.getLogger(__name__)

__all__ = [
    "CallbackHandler",
    "ConnectHandler",
    "EventHandler",
    "LuxHubClient",
]

type CallbackHandler = Callable[[str], Awaitable[None] | None]
"""Handle a menu click by callback ID, synchronously or as a coroutine."""
type EventHandler = Callable[[str, Mapping[str, object]], Awaitable[None] | None]
"""Handle a subscribed topic and its payload, synchronously or as a coroutine."""
type ConnectHandler = Callable[[], Awaitable[None] | None]
"""Restore app state after each handshake, synchronously or as a coroutine."""

# Reconnect backoff: start fast, double to a ceiling, reset on a clean session, so a
# briefly-down Hub is rejoined at once and a long-down one is retried at a sane rate.
_BASE_BACKOFF_SECONDS = 0.1
_MAX_BACKOFF_SECONDS = 5.0
# Send a keepalive this often; any frame renews the lease, so a quiet client stays live.
_RENEW_INTERVAL_SECONDS = 15.0


@final
class _MenuCallbacks:
    """Order clicks behind earlier closes of their frame on this listener only."""

    _ends: EndServer
    _handler: CallbackHandler
    _starting: dict[asyncio.Future[None], str]
    _waiting: dict[asyncio.Task[None], str]
    __slots__ = ("_ends", "_handler", "_starting", "_waiting")

    def __new__(cls, ends: EndServer, handler: CallbackHandler) -> Self:
        self = super().__new__(cls)
        self._ends = ends
        self._handler = handler
        self._starting = {}
        self._waiting = {}
        return self

    def close(self, frame: RequestFrame) -> None:
        """Register before the receive loop can read another buffered message."""
        started = self._ends.start(frame)
        frame_id = frame.payload.get("frame_id")
        if isinstance(frame_id, str):
            self._starting[started] = frame_id
            started.add_done_callback(self._forget)

    def _forget(self, started: asyncio.Future[None]) -> None:
        self._starting.pop(started, None)

    async def dispatch(self, frame: CallbackFrame) -> None:
        """Keep ordinary clicks inline. Only a click overtaking a close waits."""
        target = self._ends.entry_frame(frame.callback_id)
        if target is None:
            await self._click(frame)
            return
        earlier = tuple(
            start
            for start, key in self._starting.items()
            if key == target and not start.done()
        )
        previous = next(
            (task for task in reversed(self._waiting) if self._waiting[task] == target),
            None,
        )
        if previous is not None and not previous.done():
            earlier = (*earlier, previous)
        if not earlier:
            await self._click(frame)
            return

        async def deferred() -> None:
            await asyncio.wait(earlier)
            await self._click(frame)

        task = asyncio.create_task(deferred())
        self._waiting[task] = target
        task.add_done_callback(self._finished)

    async def _click(self, frame: CallbackFrame) -> None:
        with WindowLaunch(frame.launch).serving():
            self._ends.clicked(frame.callback_id)
            result = self._handler(frame.callback_id)
            if result is not None:
                await result

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._waiting.pop(task, None)
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.error("deferred menu callback failed", exc_info=error)

    def cancel_all(self) -> None:
        """Cancel queued clicks when their original listener disconnects."""
        self._starting.clear()
        cancelled = sum(task.cancel() for task in tuple(self._waiting))
        if cancelled:
            logger.warning(
                "Disconnect: cancelled %d deferred menu callback(s); no replay",
                cancelled,
            )
        self._waiting.clear()


@final
class LuxHubClient:
    """Maintain a daemon's connection to luxd and dispatch pushed events."""

    _url: str
    _reresolve: bool
    _headers: dict[str, str]
    _menu: _MenuCallbacks
    _on_event: EventHandler
    # A receive-only client can rely on topic re-subscription.
    _on_connect: ConnectHandler | None
    _requests: RequestServer
    _ends: EndServer
    _renew_interval: float
    _topics: set[str]
    _stopped: asyncio.Event
    _connection_id: str
    _files_session: str
    __slots__ = (
        "_connection_id",
        "_ends",
        "_files_session",
        "_headers",
        "_menu",
        "_on_connect",
        "_on_event",
        "_renew_interval",
        "_requests",
        "_reresolve",
        "_stopped",
        "_topics",
        "_url",
    )

    def __new__(
        cls,
        url: str,
        identity: ClientIdentity,
        *,
        on_callback: CallbackHandler,
        on_event: EventHandler,
        on_connect: ConnectHandler | None = None,
        on_request: RequestHandler | None = None,
        ends: EndServer | None = None,
        renew_interval: float = _RENEW_INTERVAL_SECONDS,
        reresolve: bool = False,
    ) -> Self:
        # reresolve=True means this client's endpoint is luxd's port file: the
        # reconnect loop re-reads it each attempt so a luxd restart onto a new
        # port is followed, not backed off against forever. A pinned client
        # (an explicit url, e.g. a test) keeps that url across reconnects.
        """Bind the listener to a WebSocket endpoint and caller identity."""
        self = super().__new__(cls)
        self._url = url
        self._reresolve = reresolve
        self._headers = ClientHeaders.of_process(identity, os.environ)
        self._on_event = on_event
        self._on_connect = on_connect
        self._requests = RequestServer(on_request)
        self._ends = EndServer(None) if ends is None else ends
        self._menu = _MenuCallbacks(self._ends, on_callback)
        self._renew_interval = renew_interval
        self._topics = set()
        self._stopped = asyncio.Event()
        self._connection_id = ""
        self._files_session = ""
        return self

    def maintain_files(self) -> None:
        """Request the local Files maintenance registration at each handshake."""
        self._headers["X-Lux-Files-Provider"] = "1"

    @property
    def files_session(self) -> str:
        """Return this socket's credential, empty without a current registration."""
        return self._files_session

    @classmethod
    def connect(
        cls,
        identity: ClientIdentity,
        *,
        on_callback: CallbackHandler,
        on_event: EventHandler,
        on_connect: ConnectHandler | None = None,
        on_request: RequestHandler | None = None,
        ends: EndServer | None = None,
        renew_interval: float = _RENEW_INTERVAL_SECONDS,
        origin: TerminalOrigin | None = None,
    ) -> Self:
        """Build a client for ``identity``, resolving luxd's port, or raise if down.

        The first resolution is fail-fast: a missing port file means luxd is not
        running, and there is nothing to connect to yet. Once built, the client
        re-reads the port file on every reconnect (``reresolve=True``), so a later
        luxd restart onto a new port is followed rather than stranded.
        Each handshake declares the same terminal origin. The Hub resolves
        its current Room when the listener subscribes.
        """
        url = cls._read_hub_endpoint()
        if url is None:
            raise HubUnavailableError(
                "luxd is not running. Run 'lux hub install' to register the service."
            )
        listener = cls(
            url,
            identity,
            on_callback=on_callback,
            on_event=on_event,
            on_connect=on_connect,
            on_request=on_request,
            ends=ends,
            renew_interval=renew_interval,
            reresolve=True,
        )
        if origin is not None:
            # Follow the REST caller's resolved origin, including absence in tmux.
            listener._headers = ClientHeaders.to_wire(identity) | origin.to_headers()
        return listener

    @staticmethod
    def _read_hub_endpoint() -> str | None:
        """Return luxd's WebSocket URL from the current port file, or ``None``.

        ``None`` is the documented absence — luxd is down or mid-restart, so its
        port file is gone. Read fresh on each reconnect so a restart onto a new
        port is picked up.
        """
        port = HubPaths().read_port()
        return None if port is None else f"ws://127.0.0.1:{port}/ws"

    def _current_url(self) -> str | None:
        """Return the URL for the next connect attempt, re-resolving if needed.

        A pinned client returns its fixed url. A port-file client re-reads the
        port each attempt: a fresh port updates the stored url and is used;
        ``None`` (the port file gone) leaves the last-known url untouched and
        signals the caller to keep backing off until luxd reappears.
        """
        if not self._reresolve:
            return self._url
        url = self._read_hub_endpoint()
        if url is not None:
            self._url = url
        return url

    @property
    def connection_id(self) -> str:
        """The connection id the Hub bound this client to, set at each handshake."""
        return self._connection_id

    def subscribe(self, *topics: str) -> None:
        """Record topics to subscribe on every (re)connect; safe before ``listen``."""
        self._topics.update(topics)

    def stop(self) -> None:
        """Ask the receive loop to finish after its current connection closes."""
        self._stopped.set()

    async def listen(self) -> None:
        """Hold a connection open, dispatching frames, until ``stop`` — reconnecting.

        Each dropped connection backs off and rejoins, re-declaring identity in the
        handshake headers and re-subscribing, so the app sees one continuous stream.
        """
        backoff = _BASE_BACKOFF_SECONDS
        while not self._stopped.is_set():
            url = self._current_url()
            if url is None:
                # luxd is down or mid-restart (its port file is gone). Keep the
                # loop alive and back off until the port reappears, rather than
                # exiting or hammering a dead endpoint.
                await self._backoff(backoff)
                backoff = min(backoff * 2, _MAX_BACKOFF_SECONDS)
                continue
            try:
                async with websockets.connect(
                    url, additional_headers=self._headers
                ) as connection:
                    backoff = _BASE_BACKOFF_SECONDS
                    try:
                        await self._run_session(connection)
                    finally:
                        self._files_session = ""
            except (OSError, websockets.WebSocketException):
                if self._stopped.is_set():
                    return
                await self._backoff(backoff)
                backoff = min(backoff * 2, _MAX_BACKOFF_SECONDS)

    async def _backoff(self, seconds: float) -> None:
        """Sleep the current backoff, unless a stop was requested meanwhile."""
        if self._stopped.is_set():
            return
        await asyncio.sleep(seconds)

    async def _run_session(self, connection: ClientConnection) -> None:
        """Read the handshake, subscribe, re-register, then dispatch frames."""
        ready = self._parse_ready(await connection.recv())
        self._connection_id = ready.connection_id
        self._files_session = ready.files_session
        if self._topics:
            await connection.send(
                SubscribeFrame(topics=tuple(sorted(self._topics))).model_dump_json()
            )
        self._ends.bind(connection)
        # Owed ends run before on_connect: an owner restoring its content on
        # reconnect must already know which frames the user ended.
        handled = [
            await self._ends.handle(e.frame_id, e.generation) for e in ready.owed_ends
        ]
        if not all(handled):
            # The owner must not restore anything yet. Leave the leg first, so the
            # Hub does not treat the owner as connected while it waits.
            logger.error("an owed end was not handled; leaving the leg to retry")
            await connection.close()
            await self._backoff(self._ends.retry_delay())
            return
        # The Hub reports the frames it kept after an absence: the owner holds
        # them before it runs, so an update lands where the frame is.
        await self._ends.settled(ready.kept_frames)
        await self._fire_on_connect()
        renew = asyncio.create_task(self._renew_loop(connection))
        try:
            self._requests.bind(connection)
            async for raw in connection:
                await self._dispatch(raw)
        finally:
            self._menu.cancel_all()
            self._requests.cancel_all()
            self._ends.cancel_all()
            renew.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await renew

    async def _fire_on_connect(self) -> None:
        """Run the app's per-connection setup after a handshake, isolated from the loop.

        A raising ``on_connect`` is logged and the session proceeds — it does not
        reconnect. ``on_connect`` is an app side effect (re-register callbacks,
        re-push scenes), not part of the transport, so a failed registration must
        not tear down a healthy socket: coupling transport liveness to app-logic
        success would turn a deterministically-raising callback (an app bug) into a
        reconnect/backoff loop hammering luxd, and it would strip the app of control
        over its own retry. The connection stays up and keeps delivering clicks and
        events; the app retries its setup on its own schedule or at the next natural
        reconnect. This mirrors the Hub-side router wake, which also logs and
        continues rather than letting a callout kill the loop.
        """
        if self._on_connect is None:
            return
        try:
            await self._await_maybe(self._on_connect())
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("on_connect callback failed; the session continues")

    @staticmethod
    def _ready(raw: str | bytes) -> str:
        """Read the handshake frame and return the bound connection id, or raise."""
        return LuxHubClient._parse_ready(raw).connection_id

    @staticmethod
    def _parse_ready(raw: str | bytes) -> ReadyFrame:
        """Read the handshake frame, or raise.

        The first frame is the Hub's :class:`ReadyFrame`; anything else means the
        server did not open the session as promised, which is a protocol fault, not
        a value to paper over.
        """
        frame = ServerFrames.validate_json(raw)
        if not isinstance(frame, ReadyFrame):
            msg = f"expected a ready handshake, got {frame.kind!r}"
            raise ValueError(msg)
        return frame

    async def _dispatch(self, raw: str | bytes) -> None:
        """Route one server frame to its handler; a stray ready frame is ignored."""
        frame = ServerFrames.validate_json(raw)
        if isinstance(frame, CallbackFrame):
            await self._menu.dispatch(frame)
        elif isinstance(frame, EventFrame):
            await self._await_maybe(self._on_event(frame.topic, frame.payload))
        elif isinstance(frame, RequestFrame):
            if frame.service == END_SERVICE:
                self._menu.close(frame)
            else:
                self._requests.start(frame)

    async def _renew_loop(self, connection: ClientConnection) -> None:
        """Send a keepalive each interval so a quiet app's lease never lapses."""
        while True:
            await asyncio.sleep(self._renew_interval)
            await connection.send(RenewFrame().model_dump_json())

    @staticmethod
    async def _await_maybe(result: Awaitable[None] | None) -> None:
        """Await ``result`` when the handler was async; a sync handler returns None."""
        if result is not None:
            await result
