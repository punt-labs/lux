"""TileAction -- what a key can ask the tile layout to do."""

from __future__ import annotations

from enum import Enum

__all__ = ["TileAction"]


class TileAction(Enum):
    """One request to the layout; no behaviour of its own."""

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
