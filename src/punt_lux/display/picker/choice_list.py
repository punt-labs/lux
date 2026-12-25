"""ChoiceList -- the rows of one list and the one selected among them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["ChoiceList"]


@final
class ChoiceList:
    """Hold row keys and the key chosen among them.

    The choice is remembered by key. While its row is gone nothing is selected,
    and the row is selected again if it returns.
    """

    _keys: tuple[str, ...]
    _chosen: str
    __slots__ = ("_chosen", "_keys")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._keys = ()
        self._chosen = ""
        return self

    @property
    def chosen(self) -> str:
        """Return the chosen key, whether or not its row is there."""
        return self._chosen

    @property
    def index(self) -> int | None:  # PY-TS-14 OK: the chosen row may be gone
        """Return the selected row's position, or None when nothing is selected."""
        if self._chosen not in self._keys:
            return None
        return self._keys.index(self._chosen)

    @property
    def selected(self) -> str:
        """Return the selected row's key, or raise ``LookupError`` on none."""
        if self.index is None:
            msg = f"no row {self._chosen!r} to select"
            raise LookupError(msg)
        return self._chosen

    def reset(self, keys: Sequence[str], index: int = 0) -> None:
        """Take ``keys`` with the row at ``index`` selected."""
        self._keys = tuple(keys)
        self._chosen = ""
        self.select(index)

    def follow(self, keys: Sequence[str]) -> None:
        """Take ``keys``, keeping the choice."""
        self._keys = tuple(keys)

    def move(self, step: int) -> None:
        """Select the row ``step`` away, stopping at either end.

        With nothing selected a step down takes the first row, a step up the last.
        """
        here = self.index
        if step and here is None:
            self.select(0 if step > 0 else len(self._keys) - 1)
        elif here is not None:
            self.select(here + step)

    def select(self, index: int) -> None:
        """Select the row at ``index``, clamped to the rows there are."""
        if self._keys:
            self._chosen = self._keys[max(0, min(index, len(self._keys) - 1))]
