"""RequestServer — a client's answers to the typed requests the Hub relays to it.

The Hub sends a :class:`~punt_lux.wire.model.messages.relay_frames.RequestFrame`
down the listen leg (DES-107). The client's handler receives ``(service,
operation, payload)`` and returns the reply payload, or raises
:class:`RequestRefusedError` with a code and reason. Any other exception becomes a
``fault`` with a fixed reason that carries no traceback, so a client's internals
never cross the wire. Each request runs as its own task: the receive loop keeps
reading, and renewing the lease, while a request is served.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from contextvars import ContextVar
from typing import TYPE_CHECKING, Literal, Protocol, Self, cast, final

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.messages.relay_frames import (
    RefusalFrame,
    ReplyFrame,
    RequestFrame,
)
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

__all__ = ["RequestHandler", "RequestRefusedError", "RequestServer"]

logger = logging.getLogger(__name__)

type RequestHandler = Callable[
    [str, str, Mapping[str, object]],
    Awaitable[Mapping[str, object]] | Mapping[str, object],
]
"""Answer one relayed request: ``(service, operation, payload)`` to a reply payload.

An ``async def`` handler runs on the listener's event loop and may start tasks. A
plain function runs in a worker thread, so blocking I/O does not stall event
delivery or lease renewal; it has no running event loop.
"""

# The terminal behind the request being served, for the handler that asks.
_NO_ORIGIN = TerminalOrigin.none()
_ORIGIN: ContextVar[TerminalOrigin] = ContextVar("relayed_origin", default=_NO_ORIGIN)

_FAULT_REASON = "the provider failed while serving the request"
_NO_HANDLER_REASON = "this client serves no requests"


class RequestRefusedError(Exception):
    """Refuse a request with a category the caller can act on.

    The category and reason travel as the exception's ``args``, so the class holds
    no state of its own.
    ``coded`` also says whether the same request may succeed later.
    """

    @classmethod
    def coded(cls, code: str, reason: str, *, retryable: bool) -> Self:
        """Return a refusal that says whether the same request may succeed later."""
        return cls(code, reason, retryable)

    @property
    def code(self) -> Literal["rejected", "invalid_request", "not_found", "fault"]:
        """The refusal category the caller can act on."""
        return cast(
            "Literal['rejected', 'invalid_request', 'not_found', 'fault']", self.args[0]
        )

    @property
    def reason(self) -> str:
        """The refusal's reason, in words for the caller."""
        return str(self.args[1])

    @property
    def retryable(self) -> bool:
        """Whether the same request may succeed later."""
        return self.args[2:3] == (True,)


class _Sender(Protocol):
    """The one method of a connection the server needs."""

    async def send(self, text: str, /) -> None:
        """Send one text frame."""
        ...


@final
class RequestServer:
    """Serve relayed requests with one handler, each as its own task."""

    _connection: _Sender | None
    _handler: RequestHandler | None
    _tasks: set[asyncio.Task[None]]
    __slots__ = ("_connection", "_handler", "_tasks")

    def __new__(cls, handler: RequestHandler | None) -> Self:
        self = super().__new__(cls)
        self._connection = None
        self._handler = handler
        self._tasks = set()
        return self

    @staticmethod
    def current_origin() -> TerminalOrigin:
        """Return the terminal the request being served was asked from.

        Read it inside the handler, and pass it to
        ``LuxClient.for_identity(origin=...)`` to show a frame in that
        terminal's Room. Outside a handler it names none.
        """
        return _ORIGIN.get()

    def bind(self, connection: _Sender) -> None:
        """Answer on ``connection`` from now on; a session binds its own."""
        self._connection = connection

    def start(self, frame: RequestFrame) -> asyncio.Task[None]:
        """Serve ``frame`` as a task and return it; the receive loop does not wait."""
        task = asyncio.ensure_future(self.serve(frame))
        task.set_name(frame.request_id)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task[None]) -> None:
        """Forget a finished task, and log a failure nothing else would observe."""
        self._tasks.discard(task)
        if task.cancelled():
            return
        failure = task.exception()
        if failure is not None:
            logger.error(
                "relayed request %s failed unrecoverably",
                task.get_name(),
                exc_info=failure,
            )

    async def serve(self, frame: RequestFrame) -> None:
        """Answer ``frame`` on the bound connection with a reply or a refusal."""
        # Each request is its own task, so this is seen by its handler alone.
        _ORIGIN.set(TerminalOrigin.parse(frame.origin))
        answer = await self._answer(frame)
        if self._connection is None:
            msg = "a request server answers only on a bound connection"
            raise ProgrammerError(msg)
        await self._connection.send(answer)

    def cancel_all(self) -> None:
        """Cancel the requests still in flight when the session ends."""
        for task in tuple(self._tasks):
            task.cancel()

    async def _answer(self, frame: RequestFrame) -> str:
        """Return the frame to send: a reply, or a refusal when serving failed."""
        if self._handler is None:
            return RefusalFrame(
                request_id=frame.request_id, code="not_found", reason=_NO_HANDLER_REASON
            ).model_dump_json()
        try:
            result = await self._invoke(self._handler, frame)
        except RequestRefusedError as refusal:
            return RefusalFrame(
                request_id=frame.request_id,
                code=refusal.code,
                reason=refusal.reason,
                retryable=refusal.retryable,
            ).model_dump_json()
        except ProgrammerError:
            raise
        except Exception:
            logger.exception(
                "request %s (%s.%s) failed",
                frame.request_id,
                frame.service,
                frame.operation,
            )
            return self._fault(frame)
        try:
            return ReplyFrame(
                request_id=frame.request_id, payload=dict(result)
            ).model_dump_json()
        except (TypeError, ValueError):
            logger.exception(
                "request %s (%s.%s) returned a reply that cannot be sent",
                frame.request_id,
                frame.service,
                frame.operation,
            )
            return self._fault(frame)

    @staticmethod
    async def _invoke(
        handler: RequestHandler, frame: RequestFrame
    ) -> Mapping[str, object]:
        """Run ``handler`` where its kind belongs and return its reply payload."""
        args = (frame.service, frame.operation, frame.payload)
        if inspect.iscoroutinefunction(handler):
            return cast("Mapping[str, object]", await handler(*args))
        result = await asyncio.to_thread(handler, *args)
        if inspect.isawaitable(result):
            return await result
        return result

    @staticmethod
    def _fault(frame: RequestFrame) -> str:
        return RefusalFrame(
            request_id=frame.request_id, code="fault", reason=_FAULT_REASON
        ).model_dump_json()
