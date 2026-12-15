"""DistinctText: numbering lines that read the same on screen, oldest first."""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["DistinctText"]


@final
class DistinctText:
    """Hands out ordinals so that no two texts read the same once shown.

    Texts are compared as they read: they are put in NFC, characters that draw
    nothing (format characters such as the zero-width space and the direction
    marks, and the Hangul fillers) are dropped, a no-break space reads as a
    space, and trailing white space is not seen. So ``lux``, ``lu<ZWSP>x`` and
    ``lux<NBSP>`` are the same line. The first holder of a text keeps
    it; a later one takes the lowest number whose shown text nobody holds and
    nobody has reserved. A reserved text is one a later line already reads as,
    so ``Beads``, ``Beads`` and a literal ``Beads (2)`` read ``Beads``,
    ``Beads (3)`` and ``Beads (2)``. Each text's numbers are tried once in
    ascending order, so numbering a list is linear in its length.
    """

    # The Hangul fillers draw nothing though Unicode does not class them as format.
    _FILLERS: ClassVar[frozenset[str]] = frozenset("\u115f\u1160\u3164\uffa0")

    _taken: dict[str, int]
    _reserved: set[str]
    __slots__ = ("_reserved", "_taken")

    def __new__(cls, reserved: Iterable[str] = ()) -> Self:
        self = super().__new__(cls)
        self._taken = {}
        self._reserved = set(map(cls.visible, reserved))
        return self

    @classmethod
    def visible(cls, text: str) -> str:
        """Return *text* as it reads on screen, the form two texts are compared in."""
        drawn = "".join(filter(cls._draws, unicodedata.normalize("NFC", text)))
        return drawn.replace("\xa0", " ").rstrip()

    @classmethod
    def _draws(cls, char: str) -> bool:
        """Say whether *char* is seen: not a format character or a Hangul filler."""
        return unicodedata.category(char) != "Cf" and char not in cls._FILLERS

    @staticmethod
    def shown(text: str, ordinal: int) -> str:
        """Return *text* as it reads at *ordinal*: plain at 1, ``text (n)`` after."""
        return text if ordinal == 1 else f"{text} ({ordinal})"

    def hold(self, text: str) -> None:
        """Record that *text* is already shown, as it is, by something kept."""
        self._taken.setdefault(self.visible(text), 2)

    def take(self, text: str) -> int:
        """Claim *text* and return its ordinal: 1 when nobody reads it yet.

        A later ordinal is the lowest above 1 whose shown text nobody holds and no
        later line has reserved.
        """
        seen = self.visible(text)
        ordinal = self._free(text, seen) if seen in self._taken else 1
        self._taken.setdefault(self.visible(self.shown(text, ordinal)), 2)
        return ordinal

    def _free(self, text: str, seen: str) -> int:
        """Return the lowest ordinal above 1 that is neither held nor reserved."""
        ordinal = self._taken[seen]
        while self._claimed(self.shown(text, ordinal)):
            ordinal += 1
        self._taken[seen] = ordinal + 1
        return ordinal

    def _claimed(self, shown: str) -> bool:
        """Say whether *shown* reads like a held text or a reserved one."""
        seen = self.visible(shown)
        return seen in self._taken or seen in self._reserved
