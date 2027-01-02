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
    ROOMS = "Rooms"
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


@dataclass(frozen=True, slots=True)
class KeyRow:
    """One action's line in the panel."""

    group: KeyGroup
    action: KeyAction
    label: str

    def entries(self, chord_text: Callable[[KeyAction], str]) -> tuple[KeyEntry, ...]:
        """Return the action's one line."""
        return (KeyEntry(self.label, chord_text(self.action)),)


@dataclass(frozen=True, slots=True)
class RoomKeyRun:
    """One thing the ten Room digit keys do: an action per Room."""

    group: KeyGroup
    label: str
    prefix: str

    def entries(self, chord_text: Callable[[KeyAction], str]) -> tuple[KeyEntry, ...]:
        """Return one line for a run of digit keys, else a line for every Room."""
        rooms = range(1, 11)
        chords = [chord_text(KeyAction(f"{self.prefix}{n}")) for n in rooms]
        stem = chords[0].removesuffix("1")
        if chords == [f"{stem}{n % 10}" for n in rooms]:
            return (KeyEntry(self.label, f"{stem}1 … 0"),)
        return tuple(
            KeyEntry(f"{self.label} {n}", c) for n, c in zip(rooms, chords, strict=True)
        )


@final
class KeyCatalogue:
    """What the Keys panel calls each action, and its group."""

    _ROWS: ClassVar[tuple[KeyRow | RoomKeyRun, ...]] = (
        KeyRow(KeyGroup.FRAMES, KeyAction.NEW_TERMINAL, "New Terminal"),
        KeyRow(KeyGroup.FRAMES, KeyAction.PICK_TERMINAL, "New Terminal On..."),
        KeyRow(KeyGroup.FRAMES, KeyAction.RENAME_TERMINAL, "Rename Terminal"),
        KeyRow(KeyGroup.FRAMES, KeyAction.CLOSE, "Close Frame"),
        KeyRow(KeyGroup.FRAMES, KeyAction.DOCK_FRAME, "Dock Frame"),
        KeyRow(KeyGroup.FRAMES, KeyAction.UNDOCK_FRAME, "Undock Frame"),
        KeyRow(KeyGroup.FRAMES, KeyAction.TOGGLE_FLOAT, "Float / Tile Frame"),
        KeyRow(KeyGroup.FRAMES, KeyAction.TOGGLE_FULLSCREEN, "Full Screen"),
        KeyRow(KeyGroup.FOCUS, KeyAction.FOCUS_LEFT, "Focus Left"),
        KeyRow(KeyGroup.FOCUS, KeyAction.FOCUS_UP, "Focus Up"),
        KeyRow(KeyGroup.FOCUS, KeyAction.FOCUS_RIGHT, "Focus Right"),
        KeyRow(KeyGroup.FOCUS, KeyAction.FOCUS_DOWN, "Focus Down"),
        KeyRow(KeyGroup.LAYOUT, KeyAction.SWAP_LEFT, "Swap Left"),
        KeyRow(KeyGroup.LAYOUT, KeyAction.SWAP_RIGHT, "Swap Right"),
        KeyRow(KeyGroup.LAYOUT, KeyAction.SWAP_UP, "Swap Up"),
        KeyRow(KeyGroup.LAYOUT, KeyAction.SWAP_DOWN, "Swap Down"),
        KeyRow(KeyGroup.LAYOUT, KeyAction.TOGGLE_SPLIT, "Toggle Split"),
        KeyRow(KeyGroup.DISPLAY, KeyAction.TOGGLE_KEYS, "Keyboard shortcuts"),
        KeyRow(KeyGroup.DISPLAY, KeyAction.TOGGLE_NAMES, "Frame Names"),
        RoomKeyRun(KeyGroup.ROOMS, "Go to Room", "room-"),
        RoomKeyRun(KeyGroup.ROOMS, "Move to Room", "to-room-"),
        KeyRow(KeyGroup.ROOMS, KeyAction.NAME_ROOM, "Name Room"),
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
                    entry
                    for row in cls._ROWS
                    if row.group is group
                    for entry in row.entries(chord_text)
                ),
            )
            for group in KeyGroup
        )
