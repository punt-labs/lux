"""DisplayControlOperations — the display-fact reads and writes, all proxied.

The Hub cannot own an ImGui theme, a window's opacity, a GPU backend string, or
where a frame sits --- on screen, docked, or put away by the user. These
operations reach the running display over luxd's one connection through the
injected :class:`DisplayPort`; the reach-around that is gone is a tool talking
to the display directly, so there is still one code path.

Every operation answers with a typed result: a reply the result type does not
recognize is an ``OpError(rejected)``, never a fabricated success. Frame
visibility (raising a frame) is never one of these operations at all — that
is a Display-local, user-gesture-only concern (DES-088); no client op reaches
around to move a frame.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from pydantic import ValidationError

from punt_lux.operations.display_reply import DisplayReplied
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.display_frames import FrameStates
from punt_lux.wire.operations.display_info import DisplayInfo
from punt_lux.wire.operations.display_perf import DisplayPerf
from punt_lux.wire.operations.display_probe import Pong, Screenshot
from punt_lux.wire.operations.display_write import (
    FrameStateAck,
    FrameStatePatch,
)
from punt_lux.wire.operations.menu_results import Ok
from punt_lux.wire.operations.theme import ThemeState
from punt_lux.wire.operations.window import WindowSettings

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.wire.model.scope import Scope

__all__ = ["DisplayControlOperations"]

logger = logging.getLogger(__name__)


@final
class DisplayControlOperations:
    """Read and write display-process facts over luxd's one connection."""

    _port: DisplayPort
    _rooms: RoomAccess | None
    __slots__ = ("_port", "_rooms")

    def __new__(cls, port: DisplayPort, rooms: RoomAccess | None = None) -> Self:
        self = super().__new__(cls)
        self._port = port
        self._rooms = rooms
        return self

    # -- getters: typed records --------------------------------------------

    def get_display_info(self) -> DisplayInfo | OpError:
        """Return the display's backend, geometry, frame rate, and identity."""
        reply = self._port.query("get_display_info", {})
        if isinstance(reply, DisplayReplied):
            return DisplayInfo.from_payload(
                {**reply.payload, "hub_connection_id": reply.connection}
            )
        return reply.resolve()

    def get_display_perf(self) -> DisplayPerf | OpError:
        """Return the display's frame-smoothness readout for its last minute."""
        data = self._port.query("frame_perf", {}).resolve()
        return data if isinstance(data, OpError) else DisplayPerf.from_payload(data)

    def get_theme(self) -> ThemeState | OpError:
        """Return the active theme and the themes available to switch to."""
        data = self._port.query("get_theme", {}).resolve()
        return data if isinstance(data, OpError) else ThemeState.from_payload(data)

    def get_window_settings(self) -> WindowSettings | OpError:
        """Return the window's opacity, font scale, decoration, and idle rate."""
        data = self._port.query("get_window_settings", {}).resolve()
        return data if isinstance(data, OpError) else WindowSettings.from_payload(data)

    def screenshot(self, scope: Scope | None = None) -> Screenshot | OpError:
        """Capture the display's next painted frame as a PNG.

        The display answers this query one frame late, after the swap that paints
        it, so a bounded reply is the frame as presented. The picture itself comes
        back, so a caller on another machine can see it.
        """
        if self._rooms is None:
            return self._picture(self._port.query("screenshot", {}).resolve())
        ticket = self._rooms.begin(scope)
        if isinstance(ticket, OpError):
            return ticket
        # DisplayRequests correlates the numbered query. An older Display may
        # ignore params and return the desktop; only Room captures carry a label.
        payload = self._port.query("screenshot", {"room_id": ticket.room}).resolve()
        if (
            isinstance(payload, OpError)
            or not isinstance(payload.get("room_number"), int)
            or not isinstance(payload.get("room_name"), str)
        ):
            ticket.cancel(ticket.request_id)
            return OpError(code="rejected", reason="Room capture unavailable")
        return ticket.commit(ticket.request_id, lambda: self._picture(payload))

    @staticmethod
    def _picture(payload: object) -> Screenshot | OpError:
        if isinstance(payload, OpError):
            return payload
        try:
            return Screenshot.model_validate(payload)
        except ValidationError as exc:
            # The model hides its input, so this names the checks and no picture.
            logger.warning("Screenshot reply refused: %s", exc)
            reason = "screenshot reply carried no valid picture"
            return OpError(code="fault", reason=reason)

    def ping(self, wait: float | None = None) -> Pong | OpError:
        """Round-trip a ping bounded by ``wait`` seconds; return the elapsed time.

        ``wait`` of ``None`` (the default) uses the connection's standing budget,
        so an MCP caller keeps its unchanged behavior.
        """
        payload = self._port.ping(wait).resolve()
        if isinstance(payload, OpError):
            return payload
        rtt = payload.get("rtt_seconds")
        if not isinstance(rtt, int | float):
            return OpError(code="fault", reason="ping reply carried no rtt")
        return Pong(rtt_seconds=float(rtt))

    def set_frame_state(
        self, frame_id: str, patch: FrameStatePatch | OpError
    ) -> Ok | OpError:
        """Change a frame's minimize state; an empty change is a caller mistake."""
        if isinstance(patch, OpError):
            return patch
        provided = patch.provided()
        if not provided:
            return OpError(code="invalid_request", reason="no frame state provided")
        payload = self._port.query(
            "set_frame_state", {"frame_id": frame_id, **provided}
        ).resolve()
        if isinstance(payload, OpError):
            return payload
        ack = FrameStateAck.from_reply(payload)
        if isinstance(ack, OpError):
            return ack
        if ack.frame_id != frame_id:
            reason = f"set_frame_state acknowledged {ack.frame_id!r}, not {frame_id!r}"
            return OpError(code="fault", reason=reason)
        return Ok()

    def list_frames(self, scope: Scope | None = None) -> FrameStates | OpError:
        """Return every frame the display holds and where it is showing each one.

        The read that makes a closed frame observable from outside the display.
        Closing is a visibility and not an erasure (DES-088), so a frame the user
        shut is still here — a caller can no longer tell it from a frame that
        never existed by its absence, and this is where it learns the difference.

        Not a field on ``list_scenes``: that read is Hub-authoritative and never
        reaches around to the display, and where a window sits is not a fact the
        Hub has. Here it sits beside :meth:`set_frame_state`, the other
        operation over the same state.
        """
        rooms = self._rooms
        if rooms is not None:
            ticket = rooms.begin(scope)
            if isinstance(ticket, OpError):
                return ticket
            result = self._frames()

            def select() -> FrameStates | OpError:
                if isinstance(result, OpError) or scope is None:
                    return OpError(code="rejected", reason="Room frames unavailable")
                return FrameStates(
                    frames=[
                        frame
                        for frame in result.frames
                        if rooms.contains(scope, frame.frame_id)
                        and all(rooms.readable(scope, sid) for sid in frame.scene_ids)
                    ]
                )

            return ticket.commit(ticket.request_id, select)
        return self._frames()

    def _frames(self) -> FrameStates | OpError:
        data = self._port.query("list_scenes", {}).resolve()
        return data if isinstance(data, OpError) else FrameStates.from_payload(data)
