"""KeyListing -- the typed rows the Keys panel shows: groups of label and chord."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, ClassVar, final

from punt_lux.display.keys.key_action import KeyAction

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["KeyCatalogue", "KeyEntry", "KeyGroup", "KeyGroupRows"]


class KeyGroup(Enum):
    """The headings the Keys panel groups shortcuts under, in display order."""

    FRAMES = "Frames"
    FOCUS = "Focus"
    LAYOUT = "Layout"
    DISPLAY = "Display"


@dataclass(frozen=True, slots=True)
class KeyEntry:
    """One shortcut: what it does and the chord as the user presses it here."""

    label: str
    chord: str


@dataclass(frozen=True, slots=True)
class KeyGroupRows:
    """A heading and the shortcuts under it."""

    title: str
    entries: tuple[KeyEntry, ...]


@final
class KeyCatalogue:
    """What the Keys panel calls each action, and its group."""

    _ENTRIES: ClassVar[tuple[tuple[KeyGroup, KeyAction, str], ...]] = (
        (KeyGroup.FRAMES, KeyAction.NEW_TERMINAL, "New Terminal"),
        (KeyGroup.FRAMES, KeyAction.PICK_TERMINAL, "New Terminal On..."),
        (KeyGroup.FRAMES, KeyAction.CLOSE, "Close Frame"),
        (KeyGroup.FRAMES, KeyAction.DOCK_FRAME, "Dock Frame"),
        (KeyGroup.FRAMES, KeyAction.UNDOCK_FRAME, "Undock Frame"),
        (KeyGroup.FRAMES, KeyAction.TOGGLE_FLOAT, "Float / Tile Frame"),
        (KeyGroup.FRAMES, KeyAction.TOGGLE_FULLSCREEN, "Full Screen"),
        (KeyGroup.FOCUS, KeyAction.FOCUS_LEFT, "Focus Left"),
        (KeyGroup.FOCUS, KeyAction.FOCUS_UP, "Focus Up"),
        (KeyGroup.FOCUS, KeyAction.FOCUS_RIGHT, "Focus Right"),
        (KeyGroup.FOCUS, KeyAction.FOCUS_DOWN, "Focus Down"),
        (KeyGroup.LAYOUT, KeyAction.SWAP_LEFT, "Swap Left"),
        (KeyGroup.LAYOUT, KeyAction.SWAP_RIGHT, "Swap Right"),
        (KeyGroup.LAYOUT, KeyAction.SWAP_UP, "Swap Up"),
        (KeyGroup.LAYOUT, KeyAction.SWAP_DOWN, "Swap Down"),
        (KeyGroup.LAYOUT, KeyAction.TOGGLE_SPLIT, "Toggle Split"),
        (KeyGroup.DISPLAY, KeyAction.TOGGLE_KEYS, "Keys"),
        (KeyGroup.DISPLAY, KeyAction.TOGGLE_NAMES, "Frame Names"),
    )

    @classmethod
    def listing(
        cls, chord_text: Callable[[KeyAction], str]
    ) -> tuple[KeyGroupRows, ...]:
        """Return every action under its group, with ``chord_text`` of each."""
        return tuple(
            KeyGroupRows(
                group.value,
                tuple(
                    KeyEntry(label, chord_text(action))
                    for g, action, label in cls._ENTRIES
                    if g is group
                ),
            )
            for group in KeyGroup
        )
