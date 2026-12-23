"""KeyAction -- every Display action a keymap file can name, and what it runs."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Self

from punt_lux.display.tiling.tile_action import TileAction

__all__ = ["HubItem", "KeyAction"]


@dataclass(frozen=True, slots=True)
class HubItem:
    """A Hub menu item a key fires, found by the id the Hub registered it under."""

    item_id: str


class KeyAction(Enum):
    """One bindable action, named as a keymap file spells it.

    Every tile action is one, spelled with hyphens (``toggle-split``). The one
    other is the Hub's New terminal menu item.
    """

    NEW_TERMINAL = "new-terminal"
    CLOSE = "close"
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

    @classmethod
    def named(cls, name: str) -> Self:
        """Return the action a file calls ``name``, or raise ``ValueError``."""
        try:
            return cls(name)
        except ValueError:
            msg = f"unknown action {name!r}"
            raise ValueError(msg) from None

    @property
    def target(self) -> TileAction | HubItem:
        """Return what pressing this action's chord runs."""
        if self is KeyAction.NEW_TERMINAL:
            return HubItem("terminal")
        return TileAction(self.value.replace("-", "_"))
