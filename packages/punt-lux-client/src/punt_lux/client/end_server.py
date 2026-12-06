"""EndServer — an owner's handling of the ends the Hub reports (DES-109).

The user closing a frame the owner declared ``owner`` reaches the owner two ways.
While the owner holds a listen leg, the Hub sends a relayed request (service
``frame``, operation ``end``); the server runs the owner's end handler and
replies, or refuses so the Hub leaves the content in place. While it holds none,
the Hub removes the content and keeps the end owed: the ready frame of the
owner's next handshake lists it, the server runs the handler for each, and only
after the handler returns acknowledges the end, which the Hub keeps owed until
then. Delivery of an owed end is at least once, so a handler must be idempotent.

Owners reuse frame ids. The server skips an end only when the owner holds a later
generation of that frame, learned from the show's reply through
:meth:`note_generation`; an owner that holds none (a restarted one) always acts.
"""

from __future__ import annotations

import inspect
import logging
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.messages.end_notices import AckEndFrame

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping

    from punt_lux.wire.model.messages.end_notices import OwedEnd

__all__ = ["END_SERVICE", "EndHandler", "EndServer"]

# The service name the Hub addresses an owner's end request to.
END_SERVICE = "frame"

logger = logging.getLogger(__name__)

type EndHandler = Callable[[str, int], Awaitable[None] | None]
"""End what a frame means: ``(frame_id, generation)``; it must be idempotent."""


class _Sender(Protocol):
    """The one method of a connection the server needs."""

    async def send(self, text: str, /) -> None:
        """Send one text frame."""
        ...


@final
class EndServer:
    """Run the owner's end handler for each end the Hub reports, then acknowledge."""

    _connection: _Sender | None
    _handler: EndHandler | None
    _held: dict[str, int]
    __slots__ = ("_connection", "_handler", "_held")

    def __new__(cls, handler: EndHandler | None) -> Self:
        self = super().__new__(cls)
        self._connection = None
        self._handler = handler
        self._held = {}
        return self

    def bind(self, connection: _Sender) -> None:
        """Acknowledge on ``connection`` from now on; a session binds its own."""
        self._connection = connection

    def note_generation(self, frame_id: str, generation: int) -> None:
        """Record the generation the owner's latest show into ``frame_id`` returned."""
        self._held[frame_id] = max(generation, self._held.get(frame_id, 0))

    async def serve_request(
        self, service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Answer the Hub's relayed end request: run the handler, or refuse it.

        A request for a generation the owner has already replaced is answered
        without running the handler: that frame is gone. A refusal leaves the
        content in place on the Hub.
        """
        frame_id, generation = payload.get("frame_id"), payload.get("generation")
        if (
            service != END_SERVICE
            or operation != "end"
            or not isinstance(frame_id, str)
            or not isinstance(generation, int)
        ):
            raise RequestRefusedError.coded(
                "invalid_request",
                "expected frame.end with frame_id and generation",
                retryable=False,
            )
        if self._handler is None:
            raise RequestRefusedError.coded(
                "not_found", "this client has no end handler", retryable=False
            )
        if self._held.get(frame_id, 0) <= generation and not await self._run(
            frame_id, generation
        ):
            raise RequestRefusedError.coded(
                "fault", "the end handler failed", retryable=True
            )
        return {}

    async def handle_all(self, ends: Iterable[OwedEnd]) -> None:
        """Handle every owed end, oldest first, before the owner restores anything."""
        for end in ends:
            await self.handle(end.frame_id, end.generation)

    async def handle(self, frame_id: str, generation: int) -> None:
        """Run the end handler for one end, then acknowledge it.

        An end for a generation older than the one the owner holds is acknowledged
        without running the handler: it describes a frame already replaced. With no
        handler, or when the handler raises, nothing is acknowledged and the Hub
        lists the end again on the next handshake.
        """
        if self._held.get(frame_id, 0) > generation:
            logger.info("end of %s skipped: a later generation is held", frame_id)
        elif not await self._run(frame_id, generation):
            return
        await self._acknowledge(frame_id, generation)

    async def _run(self, frame_id: str, generation: int) -> bool:
        """Run the handler; say whether it ran to completion."""
        if self._handler is None:
            logger.warning(
                "end of %s owed but this client has no end handler", frame_id
            )
            return False
        try:
            result = self._handler(frame_id, generation)
            if inspect.isawaitable(result):
                await result
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("end handler for %s failed; the end stays owed", frame_id)
            return False
        return True

    async def _acknowledge(self, frame_id: str, generation: int) -> None:
        if self._connection is None:
            msg = "an end server acknowledges only on a bound connection"
            raise ProgrammerError(msg)
        ack = AckEndFrame(frame_id=frame_id, generation=generation)
        await self._connection.send(ack.model_dump_json())
