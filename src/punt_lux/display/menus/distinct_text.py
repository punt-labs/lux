"""DistinctText: numbering lines that read the same, oldest first (DES-064)."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["DistinctText"]


@final
class DistinctText:
    """The one rule for telling equal lines apart: the first keeps its text."""

    __slots__ = ()

    @staticmethod
    def shown(text: str, ordinal: int) -> str:
        """Return *text* as it reads at *ordinal*: plain at 1, ``text (n)`` after."""
        return text if ordinal == 1 else f"{text} ({ordinal})"

    @staticmethod
    def ordinals(texts: Iterable[str]) -> list[int]:
        """Return each line's ordinal, so no two read the same once shown.

        A line takes the first ordinal whose shown text no earlier line holds, so
        a number never lands on a line that already reads that way.
        """
        taken: set[str] = set()
        ordinals: list[int] = []
        for text in texts:
            ordinal = next(
                n for n in count(1) if DistinctText.shown(text, n) not in taken
            )
            taken.add(DistinctText.shown(text, ordinal))
            ordinals.append(ordinal)
        return ordinals
