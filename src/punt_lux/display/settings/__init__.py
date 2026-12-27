"""The Display's settings: what a person chose, kept across restarts."""

from __future__ import annotations

from .choice import Choice
from .remembered_chrome import RememberedChrome
from .setting import (
    ALWAYS_ON_TOP,
    BORDERLESS,
    FRAME_NAMES,
    INTERFACE_FACE,
    INTERFACE_SIZE,
    OPACITY,
    TERMINAL_FACE,
    TERMINAL_SIZE,
    THEME,
    TILE_FRAMES,
    Setting,
)
from .settings_file import SettingsFile
from .store import SettingsStore

__all__ = [
    "ALWAYS_ON_TOP",
    "BORDERLESS",
    "FRAME_NAMES",
    "INTERFACE_FACE",
    "INTERFACE_SIZE",
    "OPACITY",
    "TERMINAL_FACE",
    "TERMINAL_SIZE",
    "THEME",
    "TILE_FRAMES",
    "Choice",
    "RememberedChrome",
    "Setting",
    "SettingsFile",
    "SettingsStore",
]
