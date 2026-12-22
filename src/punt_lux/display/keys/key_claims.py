"""KeyClaims -- the chords the Display consumed this frame, so a terminal skips them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.display.keys.chord import Chord

__all__ = ["KeyClaims"]


@final
class KeyClaims:
    """Hold this frame's claimed chords; the render thread alone reads and writes."""

    _claimed: set[Chord]
    __slots__ = ("_claimed",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._claimed = set()
        return self

    @classmethod
    def shared(cls) -> KeyClaims:
        """Return the Display's one set of claims, which its terminals consult."""
        return _SHARED

    def begin_frame(self) -> None:
        """Forget last frame's claims."""
        self._claimed.clear()

    def claim(self, chord: Chord) -> None:
        """Record that the Display consumed ``chord`` this frame."""
        self._claimed.add(chord)

    def is_claimed(self, chord: Chord) -> bool:
        """Return whether ``chord`` was consumed this frame."""
        return chord in self._claimed

    @property
    def any_claimed(self) -> bool:
        """Return whether any chord was consumed this frame."""
        return bool(self._claimed)


_SHARED = KeyClaims()
