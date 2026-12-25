"""DisplayCommand -- what a key can ask the Display itself to do."""

from __future__ import annotations

from enum import Enum

__all__ = ["DisplayCommand"]


class DisplayCommand(Enum):
    """One request to the Display, neither a tile move nor a Hub menu item."""

    PICK_TERMINAL = "pick-terminal"
    SHOW_KEYS = "show-keys"
    TOGGLE_NAMES = "toggle-names"
    UNDOCK_FRAME = "undock-frame"
