"""KeyClaims -- the chords the Display consumed this frame, so a terminal skips them."""

from __future__ import annotations

from enum import Enum, auto
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.display.keys.chord import Chord

__all__ = ["KeyClaims"]


class _Reader(Enum):
    """Who, besides the Display's chords, reads this frame's keys."""

    TERMINAL = auto()
    PANEL = auto()
    FIELD = auto()


@final
class KeyClaims:
    """Hold this frame's claimed chords; the render thread alone reads and writes."""

    _claimed: set[Chord]
    _withheld: frozenset[int]
    _reader: _Reader
    __slots__ = ("_claimed", "_reader", "_withheld")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._claimed = set()
        self._withheld = frozenset()
        self._reader = _Reader.TERMINAL
        return self

    @classmethod
    def shared(cls) -> KeyClaims:
        """Return the Display's one set of claims, which its terminals consult."""
        return _SHARED

    def begin_frame(self) -> None:
        """Forget last frame's claims."""
        self._claimed.clear()
        self._withheld = frozenset()
        self._reader = _Reader.TERMINAL

    def claim(self, chord: Chord) -> None:
        """Record that the Display consumed ``chord`` this frame."""
        self._claimed.add(chord)

    def withhold(self, keys: frozenset[int]) -> None:
        """Keep ``keys``, and any already withheld, from terminals this frame."""
        self._withheld |= keys

    def hold_all(self) -> None:
        """Keep every key from terminals for this frame: a field is typed in."""
        self._reader = _Reader.FIELD

    def leave_to_panel(self) -> None:
        """Record that a panel of the Display's own reads this frame's keys."""
        self._reader = _Reader.PANEL

    @property
    def is_panel_read(self) -> bool:
        """Return whether this frame's keys are a panel's, so none is lost."""
        return self._reader is _Reader.PANEL

    @property
    def is_withholding(self) -> bool:
        """Return whether some key is being kept from terminals."""
        return bool(self._withheld)

    def unwithheld(self, keymap: Mapping[int, int]) -> Iterator[tuple[int, int]]:
        """Yield the entries of ``keymap`` whose key a terminal may read."""
        return (item for item in keymap.items() if item[0] not in self._withheld)

    def is_claimed(self, chord: Chord) -> bool:
        """Return whether ``chord`` was consumed this frame."""
        return chord in self._claimed

    @property
    def any_claimed(self) -> bool:
        """Return whether terminals must leave this frame's keys alone."""
        return self._reader is _Reader.FIELD or bool(self._claimed)


_SHARED = KeyClaims()
