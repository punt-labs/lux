"""DistinctText: numbering lines that read the same on screen, oldest first."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

__all__ = ["DistinctText"]


@final
class DistinctText:
    """Hands out ordinals so that no two texts read the same once shown.

    Texts are compared as they read: zero-width characters are not seen, so
    ``lux`` and ``lu<ZWSP>x`` are the same line. The first holder of a text keeps
    it; a later one takes the lowest number whose shown text nobody holds and
    nobody has reserved. A reserved text is one a later line already reads as,
    so ``Beads``, ``Beads`` and a literal ``Beads (2)`` read ``Beads``,
    ``Beads (3)`` and ``Beads (2)``. Each text's numbers are tried once in
    ascending order, so numbering a list is linear in its length.
    """

    _INVISIBLE: ClassVar[dict[int, None]] = dict.fromkeys(map(ord, "­​‌‍⁠﻿"))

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
        """Return *text* as it reads: without the characters that draw nothing."""
        return text.translate(cls._INVISIBLE)

    @staticmethod
    def shown(text: str, ordinal: int) -> str:
        """Return *text* as it reads at *ordinal*: plain at 1, ``text (n)`` after."""
        return text if ordinal == 1 else f"{text} ({ordinal})"

    @classmethod
    def ordinals(cls, texts: Sequence[str]) -> list[int]:
        """Return each text's ordinal, every one of them reserved from the start."""
        distinct = cls(texts)
        return [distinct.take(text) for text in texts]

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
