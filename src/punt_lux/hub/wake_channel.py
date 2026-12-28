"""The MCP channel server luxd speaks on one Claude Code notice connection.

It offers no tools. Claude Code declares the connection a channel from the
``claude/channel`` capability and turns each notification on it into a prompt
for the session, which is what wakes an idle one. The text is fixed and carries
nothing a click or a publisher chose.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, ClassVar, Self, cast, final

from starlette.websockets import WebSocketDisconnect

from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.notice_schedule import NoticeSchedule
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from starlette.websockets import WebSocket

    from punt_lux.hub.inbox_registry import InboxRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.listen import ServerFrame

__all__ = ["WakeChannel"]

logger = logging.getLogger(__name__)

_PROTOCOL_ERROR = 1002
_NO_SUCH_METHOD = -32601


@final
class WakeChannel:
    """Serve one notice socket until it closes, watching one connection's inbox."""

    NOTICE: ClassVar[str] = (
        "Lux: input is waiting. Call the lux topic_recv tool until it returns none."
    )

    _socket: WebSocket
    _connection: ConnectionId
    _inboxes: InboxRegistry
    _outbound: asyncio.Queue[ServerFrame | InboxNotice]
    _notice: InboxNotice
    _schedule: NoticeSchedule
    _sending: asyncio.Lock
    __slots__ = (
        "_connection",
        "_inboxes",
        "_notice",
        "_outbound",
        "_schedule",
        "_sending",
        "_socket",
    )

    def __new__(
        cls, socket: WebSocket, connection: ConnectionId, inboxes: InboxRegistry
    ) -> Self:
        """Bind an accepted socket to the inbox of ``connection``."""
        self = super().__new__(cls)
        self._socket = socket
        self._connection = connection
        self._inboxes = inboxes
        self._outbound = asyncio.Queue()
        self._notice = InboxNotice(self._outbound, self._answered)
        self._schedule = NoticeSchedule()
        self._sending = asyncio.Lock()
        return self

    async def run(self) -> None:
        """Answer the client and send notices until either direction ends."""
        tasks = (
            asyncio.create_task(self._answer()),
            asyncio.create_task(self._announce()),
        )
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except ProgrammerError:
            raise
        except (WebSocketDisconnect, RuntimeError):
            logger.debug("wake socket closed")
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self._inboxes.unwatch(self._connection, self._notice)

    async def _answer(self) -> None:
        """Serve the handshake; watch the inbox once the client is initialized."""
        while True:
            try:
                decoded: object = json.loads(await self._socket.receive_text())
            except json.JSONDecodeError:
                decoded = None
            if not isinstance(decoded, dict):
                logger.info("wake client sent a message that is not JSON-RPC; closing")
                await self._socket.close(code=_PROTOCOL_ERROR)
                return
            message = cast("dict[str, object]", decoded)
            method = message.get("method")
            if method == "notifications/initialized":
                self._inboxes.watch(self._connection, self._notice)
            elif "id" in message and method is not None:
                await self._reply(message["id"], method, message.get("params"))

    async def _reply(self, request: object, method: object, params: object) -> None:
        """Answer one request: the handshake and ping, and nothing else."""
        if method == "initialize":
            offered = (
                cast("dict[str, object]", params) if isinstance(params, dict) else {}
            )
            version = offered.get("protocolVersion")
            result: dict[str, object] = {
                "protocolVersion": version,
                "capabilities": {"experimental": {"claude/channel": {}}},
                "serverInfo": {"name": "lux-notices", "version": "1"},
            }
            await self._send({"id": request, "result": result})
        elif method == "ping":
            await self._send({"id": request, "result": {}})
        else:
            error = {"code": _NO_SUCH_METHOD, "message": "method not found"}
            await self._send({"id": request, "error": error})

    async def _announce(self) -> None:
        """Send a notice when the inbox turns unread, and again while it stays so."""
        while True:
            wait = self._schedule.due_in if self._schedule.is_armed else None
            try:
                async with asyncio.timeout(wait):
                    await self._outbound.get()
            except TimeoutError:
                # A session that left takes its inbox with it, and a newer socket
                # takes over the watch; either one ends the repeats here.
                if self._inboxes.has_unread(self._connection, self._notice):
                    await self._notify()
                    self._schedule.repeated()
                else:
                    self._schedule.disarm()
                continue
            frame = self._inboxes.sample(self._connection, self._notice)
            if frame is None:
                continue
            if frame.pending:
                await self._notify()
                self._schedule.sent()
            else:
                self._schedule.disarm()

    def _answered(self) -> None:
        """Return the repeat to its first delay: the session is reading."""
        if not self._schedule.is_armed:
            return
        self._schedule.sent()
        # An unqueued token samples as nothing; it only re-times the wait.
        self._outbound.put_nowait(self._notice)

    async def _notify(self) -> None:
        await self._send(
            {
                "method": "notifications/claude/channel",
                "params": {"content": self.NOTICE},
            }
        )
        logger.info("wake notice sent")

    async def _send(self, message: dict[str, object]) -> None:
        async with self._sending:
            await self._socket.send_text(json.dumps({"jsonrpc": "2.0", **message}))
