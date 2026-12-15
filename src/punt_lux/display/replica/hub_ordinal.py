"""HubOrdinal: the number a Hub put in a project's label, and the numbers to try."""

from __future__ import annotations

import re
from itertools import chain, count
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["HubOrdinal"]


@final
class HubOrdinal:
    """The number a Hub gave a project: 1 for a bare label, ``n`` for ``base (n)``.

    A label that reads as neither carries no number. The Display prefers this
    number when it numbers the project afresh, so it agrees with the Hub.
    """

    _number: int
    __slots__ = ("_number",)

    def __new__(cls, label: str, base: str) -> Self:
        self = super().__new__(cls)
        numbered = re.fullmatch(rf"{re.escape(base)}(?: \((\d+)\))?", label)
        self._number = int(numbered.group(1) or 1) if numbered else 0
        return self

    @property
    def number(self) -> int:
        """Return the number the Hub gave, or 0 when its label carried none."""
        return self._number

    def candidates(self) -> Iterator[int]:
        """Yield the numbers to try: the Hub's when it gave one, then 1, 2, 3..."""
        return chain([self._number] if self._number > 0 else [], count(1))
