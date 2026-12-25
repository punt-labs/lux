"""KeyAction -- every Display action a keymap file can name, and what it runs."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Self

from punt_lux.display.keys.display_command import DisplayCommand
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model.session_callback import MenuLeaf
from punt_lux.wire.stream.launcher_callback import LauncherCallback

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

    Every tile action is one, spelled with hyphens (``toggle-split``). The Hub's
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

    @classmethod
    def named(cls, name: str) -> Self:
        """Return the action a file calls ``name``, or raise ``ValueError``."""
        try:
            return cls(name)
        except ValueError:
            msg = f"unknown action {name!r}"
            raise ValueError(msg) from None

    @property
    def target(self) -> TileAction | DisplayCommand | HubItem:
        """Return what pressing this action's chord runs."""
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
        return TileAction(self.value.replace("-", "_"))
