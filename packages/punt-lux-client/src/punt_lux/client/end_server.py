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
generation of that frame from the same Hub boot, learned from the show's reply
through :meth:`note_generation`; an owner that holds none (a restarted one) always
acts. The leg side, serving relayed requests and pacing retries, is :class:`EndLeg`.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

from pydantic import ValidationError

from punt_lux.client.end_leg import EndLeg, OwnerClose
from punt_lux.client.owned_frames import OwnedFrames
from punt_lux.client.owner_sequence import OwnerSequence
from punt_lux.client.push_replay import NoPushes
from punt_lux.client.request_server import RequestRefusedError
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.end_notices import AckEndFrame
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping

    from punt_lux.client.end_leg import Sender
    from punt_lux.client.push_replay import PushReplay
    from punt_lux.wire.model.messages.kept_frame import KeptFrame
    from punt_lux.wire.model.messages.relay_frames import RequestFrame
    from punt_lux.wire.operations import RenderRequest
    from punt_lux.wire.operations.render import FrameSpec

__all__ = ["END_SERVICE", "EndHandler", "EndServer"]

# The service name the Hub addresses an owner's end request to.
END_SERVICE = "frame"
_HANDSHAKE_SHOW_WAIT = 2.0

logger = logging.getLogger(__name__)

type EndHandler = Callable[[str, FrameGeneration], Awaitable[None] | None]
"""End what a frame means: ``(frame_id, generation)``; it must be idempotent."""


def _parse_end_request(
    service: str, operation: str, payload: Mapping[str, object]
) -> tuple[str, FrameGeneration]:
    """Read a relayed ``frame.end`` request, or refuse it as malformed."""
    frame_id = payload.get("frame_id")
    try:
        generation = FrameGeneration.model_validate(payload.get("generation"))
    except ValidationError:
        generation = None
    if (
        service == END_SERVICE
        and operation == "end"
        and isinstance(frame_id, str)
        and generation is not None
    ):
        return frame_id, generation
    raise RequestRefusedError.coded(
        "invalid_request",
        "expected frame.end with frame_id and generation",
        retryable=False,
    )


async def _run_handler(
    handler: EndHandler, frame_id: str, generation: FrameGeneration
) -> bool:
    """Run the owner's end handler; say whether it ran to completion.

    A coroutine function runs on the event loop. A plain function runs in a worker
    thread, as a relayed request handler does, so a handler that blocks (stopping
    a player, killing a shell) cannot stall event delivery or lease renewal.
    """
    try:
        with OwnerClose.serving(frame_id, generation):
            if inspect.iscoroutinefunction(handler):
                await handler(frame_id, generation)
            else:
                result = await asyncio.to_thread(handler, frame_id, generation)
                if inspect.isawaitable(result):
                    await result
    except ProgrammerError:
        raise
    except Exception:
        logger.exception("end handler for %s failed; the end stays owed", frame_id)
        return False
    return True


def _frame_id_of(request: _Showing) -> str:
    """Return the target frame, including the implicit scene-id default."""
    frame = request.frame
    return request.scene_id if frame is None else frame.frame_id_for(request.scene_id)


@runtime_checkable
class _Showing(Protocol):
    """A show request: the scene it installs and the frame it names, if any."""

    @property
    def scene_id(self) -> str:
        """The scene being shown."""
        ...

    @property
    def frame(self) -> FrameSpec | None:
        """The frame the scene is shown into, or None for its own."""
        ...


@final
class EndServer:
    """Run the owner's end handler for each end the Hub reports, then acknowledge."""

    _connection: Sender | None
    _handler: EndHandler | None
    _is_settled: bool  # the leg is up and every owed end has run
    _frames: OwnedFrames
    _leg: EndLeg
    _pushes: PushReplay
    _sequence: OwnerSequence
    __slots__ = (
        "_connection",
        "_frames",
        "_handler",
        "_is_settled",
        "_leg",
        "_pushes",
        "_sequence",
    )

    def __new__(cls, handler: EndHandler | None) -> Self:
        self = super().__new__(cls)
        self._connection = None
        self._handler = handler
        self._is_settled = False
        self._frames = OwnedFrames()
        self._leg = EndLeg(self.serve_request)
        self._pushes = NoPushes()
        self._sequence = OwnerSequence()
        return self

    def bind(self, connection: Sender) -> None:
        """Acknowledge and answer on ``connection``; each session binds its own."""
        self._connection = connection
        self._is_settled = False
        self._leg.bind(connection)

    def start(self, frame: RequestFrame) -> asyncio.Future[None]:
        """Serve the request and signal when a later click may proceed."""
        return self._leg.start(frame)

    def cancel_all(self) -> None:
        """Cancel the end requests still in flight when the session ends."""
        self._is_settled = False
        self._leg.cancel_all()

    def retry_delay(self) -> float:
        """Count a handshake whose owed end failed; return the wait before the next."""
        return self._leg.retry_delay()

    def replay_through(self, pushes: PushReplay) -> None:
        """Send ``pushes``' unapplied scenes after each handshake's adoption.

        An owner may build a client per scene it shows, so ``pushes`` also takes
        over the scenes an earlier client could not get applied.
        """
        self._pushes.bequeath(pushes)
        self._pushes = pushes

    async def settled(self, kept: Iterable[KeptFrame]) -> None:
        """Note that every owed end of a handshake was handled; adopt what was kept.

        Ends run before adoption, so an owed end for a frame the user closed is
        never adopted as a frame the owner still holds. The pushes the Hub has not
        applied are then sent once, off the event loop: a push the Hub refuses
        stays held for the next handshake, which never waits on it.
        """
        self._leg.settled()
        self._frames.adopt(kept)
        self._is_settled = True
        await asyncio.to_thread(self._pushes.replay, self.note_shown)

    def note_generation(self, frame_id: str, generation: FrameGeneration) -> None:
        """Record the generation the owner's latest show into ``frame_id`` returned.

        A generation from a Hub boot other than the one held replaces it: the Hub
        restarted, and what the owner held belongs to a frame the Hub no longer has.
        """
        self._frames.remember(frame_id, generation)

    def serves_ends(self) -> bool:
        """Return whether this server has a handler to end a frame with."""
        return self._handler is not None

    def stamped(self, request: RenderRequest | OpError) -> RenderRequest | OpError:
        """Return ``request`` as this process's push or show, whichever it is.

        A scene for a frame the owner holds is a push, numbered so the Hub applies
        only the newer of two that cross. A scene for any other frame is a show,
        given an id the owner can ask the outcome of. Both draw on one process
        nonce, so a restarted owner is never mistaken for the one before it. A
        refusal made before the request existed passes through unstamped.
        """
        if isinstance(request, OpError):
            return request
        if self._frames.holds(request.frame_key()):
            return request.pushed(self._sequence.next_push())
        return request.showing(self._sequence.next_request())

    def show[T: _Showing](
        self, request: T, send: Callable[[T], SceneShown | OpError]
    ) -> SceneShown | OpError:
        """Publish the Hub's answer before a racing end checks this frame."""
        with self._frames.showing(_frame_id_of(request)):
            result = send(request)
            self.note_shown(request, result)
            return result

    def note_shown(self, request: object, result: object) -> None:
        """Record what the Hub answered a scene: its generation, or that it is gone.

        A failed show returns no generation and records nothing, so a stale notice
        is skipped only for a frame the Hub actually replaced. An answer that the
        frame holds no content makes the owner stop holding a frame no menu entry
        names, but only once the handshake has run the owed ends. Before that the
        Hub may owe an end for a window the person closed, and a show would open
        it again.
        """
        if not isinstance(request, _Showing):
            return
        frame_id = _frame_id_of(request)
        if isinstance(result, SceneShown) and result.frame_generation is not None:
            self._frames.remember(frame_id, result.frame_generation)
        elif self._is_settled and isinstance(result, OpError) and result.frame_gone():
            self._frames.refused(frame_id)

    def note_removed(self, frame_id: str, result: object) -> None:
        """Let go of a frame the owner removed itself, or found already gone.

        Removing is how an owner asks to open a frame again without a click. A
        push still buffered for it is older than the removal, so it is dropped.
        """
        if not isinstance(result, OpError) or result.frame_gone():
            self._frames.forget(frame_id)
            self._pushes.forget(frame_id)

    def note_scene_cleared(self, scene_id: str, result: object) -> None:
        """Let go of what the owner cleared with one scene.

        A scene with no frame of its own is its frame, so its id names that
        frame. A buffered push is dropped only if it is of this scene.
        """
        if not isinstance(result, OpError) or result.frame_gone():
            self._frames.forget(scene_id)
            self._pushes.forget_scene(scene_id)

    def note_cleared_all(self, result: object) -> None:
        """Let go of every frame once the owner removed all its scenes."""
        if not isinstance(result, OpError) or result.frame_gone():
            self._frames.cleared_all()
            self._pushes.forget_all()

    def note_entry(self, callback_id: str, frame_id: str | None) -> None:
        """Record the frame the owner's menu entry ``callback_id`` asks for."""
        self._frames.bind_entry(callback_id, frame_id)

    def entry_frame(self, callback_id: str) -> str | None:
        """Return the frame requested by this entry, if any."""
        return self._frames.entry_frame(callback_id)

    def clicked(self, callback_id: str) -> None:
        """Make the next scene for a clicked entry's frame a show.

        The person asked for the frame, so it opens even if the Hub lost it. A
        push still buffered for it is older than that show and is dropped.
        """
        for frame_id in self._frames.click(callback_id):
            self._pushes.discard_pending(frame_id)

    async def serve_request(
        self, service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Answer the Hub's relayed end request: run the handler, or refuse it.

        A request for a generation the owner has already replaced is answered
        without running the handler: that frame is gone. A refusal leaves the
        content in place on the Hub.
        """
        frame_id, generation = _parse_end_request(service, operation, payload)
        if self._handler is None:
            raise RequestRefusedError.coded(
                "not_found", "this client has no end handler", retryable=False
            )
        # A refused live relay is never redelivered. Keep later clicks behind
        # it until the REST worker finishes or the listener disconnects.
        if await self._frames.replaced(frame_id, generation):
            self._leg.starting_handler()
            return {}
        # Async handlers enter before the next loop turn. A synchronous handler
        # may still be queued in the executor, so keep its click waiting.
        if inspect.iscoroutinefunction(self._handler):
            self._leg.starting_handler()
        if not await _run_handler(self._handler, frame_id, generation):
            raise RequestRefusedError.coded(
                "fault", "the end handler failed", retryable=True
            )
        self._ran(frame_id, generation)
        return {}

    def _ran(self, frame_id: str, generation: FrameGeneration) -> None:
        """Note that the end of this showing ran, and drop the push held for it.

        A push buffered for an ended frame must never replay: it would show again
        what the user closed.
        """
        if self._frames.ended(frame_id, generation):
            self._pushes.forget(frame_id)

    async def handle(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Run the end handler for one owed end, then acknowledge it.

        An end for a generation older than the one the owner holds, or one whose
        handler already ran in this process, is acknowledged without running the
        handler again. With no
        handler, or when the handler raises, nothing is acknowledged and the Hub
        lists the end again on the next handshake. Retry when a handler raises
        or a show is still pending. A client with no handler warns
        and leaves the end owed, but is not failing, so it still connects.
        """
        try:
            async with asyncio.timeout(_HANDSHAKE_SHOW_WAIT):
                replaced = await self._frames.replaced(frame_id, generation)
        except TimeoutError:
            logger.warning("Frame show still pending; leaving the end owed")
            return False
        if replaced:
            logger.info("end of %s skipped: replaced or already ended", frame_id)
        elif self._handler is None:
            logger.warning(
                "end of %s owed but this client has no end handler", frame_id
            )
            return True
        elif not await _run_handler(self._handler, frame_id, generation):
            return False
        else:
            self._ran(frame_id, generation)
        if self._connection is None:
            msg = "an end server acknowledges only on a bound connection"
            raise ProgrammerError(msg)
        ack = AckEndFrame(frame_id=frame_id, generation=generation)
        await self._connection.send(ack.model_dump_json())
        return True
