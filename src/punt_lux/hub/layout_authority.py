"""Restrict placement decisions to one authenticated Display connection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.room_placement import RoomPlacement


@final
class LayoutAuthority:
    """Bind one layout per dial. Retain withdrawal serials against late delivery."""

    _dial: str
    _layout: str
    _collision: bool
    _places: dict[str, RoomPlacement]
    _initial: dict[str, tuple[FrameGeneration, str, str]]
    __slots__ = ("_collision", "_dial", "_initial", "_layout", "_places")

    def __new__(cls, dial: str) -> Self:
        self = super().__new__(cls)
        self._dial = dial
        self._layout = ""
        self._collision = False
        self._places = {}
        self._initial = {}
        return self

    @property
    def layout_id(self) -> str:
        """Return an empty string while unconfirmed or after contradictory claims."""
        return "" if self._collision else self._layout

    def accepts(self, received_on: str) -> bool:
        """Reject delayed launches from a retired or contradictory Display."""
        return not self._collision and self._dial == received_on

    def admit(
        self, frame: str, decision: RoomPlacement, received_on: str
    ) -> Literal["stale", "collision", "changed"]:
        """Never let a prior connection or an older serial authorize new work."""
        if not self.accepts(received_on):
            return "stale"
        previous = self._places.get(frame)
        if decision.conflicts_with(previous):
            self._collision = True
            return "collision"
        if not decision.supersedes(previous):
            return "stale"
        identity = decision.layout_id
        if identity and self._layout and self._layout != identity:
            self._collision = True
            return "collision"
        self._layout = self._layout or identity
        self._places[frame] = decision
        self._initial.pop(frame, None)
        return "changed"

    def refuse(self, received_on: str) -> bool:
        """Withdraw every claim on a malformed current connection only."""
        if self._dial != received_on or self._collision:
            return False
        self._collision = True
        return True

    def inherit(self, frame: str, generation: FrameGeneration, room: str) -> bool:
        """Bind one creation-time assignment until the Display reports the frame."""
        if self._collision or not room or frame in self._places:
            return False
        if self.hint(frame, generation):
            return False
        # The first window may arrive before this dial has confirmed its layout.
        # Preserve the click across repaints without giving the caller a seat.
        self._initial[frame] = (generation, room, self.layout_id)
        return True

    def hint(self, frame: str, generation: FrameGeneration) -> str | None:
        """Keep a pending first paint separate from authority to read a Room."""
        held = self._initial.get(frame)
        return (
            held[1] if held and held[0] == generation and not self._collision else None
        )

    def initial(self, frame: str, generation: FrameGeneration) -> str | None:
        """Read only an inheritance from this dial and this exact showing."""
        held = self._initial.get(frame)
        if (
            self.layout_id
            and held
            and held[0] == generation
            and held[2] == self.layout_id
        ):
            return held[1]
        return None

    def get(self, frame: str) -> RoomPlacement | None:
        """Return a confirmed placement or deny access."""
        held = self._places.get(frame)
        if held and self.layout_id and held.layout_id == self.layout_id:
            return held
        return None

    def forget(self, frame: str) -> bool:
        """Retire a closed frame and report whether it had an assignment."""
        first = self._initial.pop(frame, None)
        last = self._places.pop(frame, None)
        return first is not None or last is not None
