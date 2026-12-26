"""TileAction -- what a key, chip or menu can ask the tile layout to do."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from punt_lux.display.tiling.rooms import Rooms

__all__ = [
    "LayoutAction",
    "MoveToRoom",
    "NameRoom",
    "RenameTerminal",
    "SwitchRoom",
    "TileAction",
]


class TileAction(Enum):
    """One request about the selected frame; no behaviour of its own."""

    CLOSE = "close"
    DOCK_FRAME = "dock_frame"
    FOCUS_LEFT = "focus_left"
    FOCUS_UP = "focus_up"
    FOCUS_RIGHT = "focus_right"
    FOCUS_DOWN = "focus_down"
    SWAP_LEFT = "swap_left"
    SWAP_RIGHT = "swap_right"
    SWAP_UP = "swap_up"
    SWAP_DOWN = "swap_down"
    TOGGLE_SPLIT = "toggle_split"
    TOGGLE_FULLSCREEN = "toggle_fullscreen"
    TOGGLE_FLOAT = "toggle_float"


@dataclass(frozen=True, slots=True)
class _RoomAction:
    """A request that names a Room by its number."""

    number: int

    def __post_init__(self) -> None:
        if not 1 <= self.number <= Rooms.MAX_COUNT:
            msg = f"no room {self.number}; rooms are 1 to {Rooms.MAX_COUNT}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SwitchRoom(_RoomAction):
    """Put a Room on screen."""


@dataclass(frozen=True, slots=True)
class MoveToRoom(_RoomAction):
    """Send the selected frame to a Room; the view stays."""


@dataclass(frozen=True, slots=True)
class NameRoom:
    """Open the field that names the Room on screen."""


@dataclass(frozen=True, slots=True)
class RenameTerminal:
    """Open the field that renames the selected terminal."""


type LayoutAction = TileAction | SwitchRoom | MoveToRoom | NameRoom | RenameTerminal
