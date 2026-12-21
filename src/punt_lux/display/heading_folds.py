"""Which markdown blocks have had their headings folded on opening."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["HeadingFolds"]


@final
class HeadingFolds:
    """Remember which blocks have had their headings folded on opening.

    ``dialect.headings == "folded"`` is the state a block opens in; the reader
    may unfold afterwards, so the fold is asked for once per block.
    """

    _done: set[str]
    __slots__ = ("_done",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._done = set()
        return self

    def is_due(self, elem: MarkdownElement) -> bool:
        """Report whether ``elem`` opens folded and has not been folded yet."""
        if elem.features.dialect.headings != "folded" or elem.id in self._done:
            return False
        self._done.add(elem.id)
        return True
