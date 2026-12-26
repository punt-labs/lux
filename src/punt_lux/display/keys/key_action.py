"""KeyAction -- every Display action a keymap file can name, and what it runs."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Self

from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    RenameTerminal,
    SwitchRoom,
    TileAction,
)
from punt_lux.wire.model.session_callback import MenuLeaf
from punt_lux.wire.stream.launcher_callback import LauncherCallback

if TYPE_CHECKING:
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["HubItem", "KeyAction"]


@dataclass(frozen=True, slots=True)
class HubItem:
    """A Hub command a key fires, found by the callback id its owner registered."""

    item_id: str

    @classmethod
    def named_by(cls, wire_id: str) -> Self:
        """Return the Hub item the leaf id ``wire_id`` names, as the Hub sent it.

        A callback's leaf id names the command its owner registered, on
        whichever connection. Any other id names an item no key layout holds.
        """
        return cls(MenuLeaf.callback_id(wire_id))


class KeyAction(Enum):
    """One bindable action, named as a keymap file spells it.

    Every tile action is one, as is going or moving to each Room, spelled with
    hyphens (``toggle-split``). The Hub's
    New terminal menu item is one, and so are the Display commands: the New
    terminal panel, the Keys panel and Frame Names.
    """

    NEW_TERMINAL = "new-terminal"
    PICK_TERMINAL = "pick-terminal"
    CLOSE = "close"
    DOCK_FRAME = "dock-frame"
    UNDOCK_FRAME = "undock-frame"
    FOCUS_LEFT = "focus-left"
    FOCUS_UP = "focus-up"
    FOCUS_RIGHT = "focus-right"
    FOCUS_DOWN = "focus-down"
    SWAP_LEFT = "swap-left"
    SWAP_RIGHT = "swap-right"
    SWAP_UP = "swap-up"
    SWAP_DOWN = "swap-down"
    TOGGLE_SPLIT = "toggle-split"
    TOGGLE_FULLSCREEN = "toggle-fullscreen"
    TOGGLE_FLOAT = "toggle-float"
    TOGGLE_KEYS = "toggle-keys"
    TOGGLE_NAMES = "toggle-names"
    ROOM_1 = "room-1"
    ROOM_2 = "room-2"
    ROOM_3 = "room-3"
    ROOM_4 = "room-4"
    ROOM_5 = "room-5"
    ROOM_6 = "room-6"
    ROOM_7 = "room-7"
    ROOM_8 = "room-8"
    ROOM_9 = "room-9"
    ROOM_10 = "room-10"
    TO_ROOM_1 = "to-room-1"
    TO_ROOM_2 = "to-room-2"
    TO_ROOM_3 = "to-room-3"
    TO_ROOM_4 = "to-room-4"
    TO_ROOM_5 = "to-room-5"
    TO_ROOM_6 = "to-room-6"
    TO_ROOM_7 = "to-room-7"
    TO_ROOM_8 = "to-room-8"
    TO_ROOM_9 = "to-room-9"
    TO_ROOM_10 = "to-room-10"
    NAME_ROOM = "name-room"
    RENAME_TERMINAL = "rename-terminal"

    @classmethod
    def named(cls, name: str) -> Self:
        """Return the action a file calls ``name``, or raise ``ValueError``."""
        try:
            return cls(name)
        except ValueError:
            msg = f"unknown action {name!r}"
            raise ValueError(msg) from None

    @property
    def target(self) -> LayoutAction | DisplayCommand | HubItem:
        """Return what pressing this action's chord runs."""
        if self is KeyAction.NAME_ROOM:
            return NameRoom()
        if self is KeyAction.RENAME_TERMINAL:
            return RenameTerminal()
        if self is KeyAction.NEW_TERMINAL:
            return HubItem(LauncherCallback().callback_id)
        if self is KeyAction.PICK_TERMINAL:
            return DisplayCommand.PICK_TERMINAL
        if self is KeyAction.TOGGLE_KEYS:
            return DisplayCommand.SHOW_KEYS
        if self is KeyAction.UNDOCK_FRAME:
            return DisplayCommand.UNDOCK_FRAME
        if self is KeyAction.TOGGLE_NAMES:
            return DisplayCommand.TOGGLE_NAMES
        if self.value.startswith("room-"):
            return SwitchRoom(int(self.value.removeprefix("room-")))
        if self.value.startswith("to-room-"):
            return MoveToRoom(int(self.value.removeprefix("to-room-")))
        return TileAction(self.value.replace("-", "_"))
