"""LogFilter — one log's Display-local filter text and minimum level.

The filter is in-progress input the user is typing, so it is Display-local view
state (DES-046): it lives in the scene's ``WidgetState`` keyed by the log's id and
never round-trips to the Hub. ``visible`` returns the indices of the lines that
pass, memoised against the very tuple of lines it was computed for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.log_growth import LogGrowth
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.elements.log_lines import LogLines

__all__ = ["LogFilter"]


@dataclass(frozen=True, slots=True)
class _Memo:
    """The indices computed for one (lines, text, min rank) triple.

    Holding ``lines`` keeps it alive, so the identity check in ``answers`` cannot
    be fooled by a freed object's address being reused.
    """

    lines: LogLines
    text: str
    min_rank: int
    indices: Sequence[int]

    def answers(self, lines: LogLines, text: str, min_rank: int) -> bool:
        """Return whether this memo was computed for exactly this triple."""
        return self.lines is lines and self.text == text and self.min_rank == min_rank

    def same_filter(self, text: str, min_rank: int) -> bool:
        """Return whether this memo was computed for this filter, on any lines."""
        return self.text == text and self.min_rank == min_rank


@final
class LogFilter:
    """Read, write and apply one log's filter text and minimum level."""

    _state: WidgetState
    _text_key: str
    _rank_key: str
    _memo_key: str
    __slots__ = ("_memo_key", "_rank_key", "_state", "_text_key")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._text_key = f"{element_id}{WidgetState.LOG_FILTER_SUFFIX}"
        self._rank_key = f"{element_id}{WidgetState.LOG_MIN_LEVEL_SUFFIX}"
        self._memo_key = f"{element_id}{WidgetState.LOG_VIEW_CACHE_SUFFIX}"
        return self

    @property
    def text(self) -> str:
        """Return the filter text the user has typed."""
        return self._state.get_str(self._text_key)

    @property
    def min_rank(self) -> int:
        """Return the lowest level rank shown; ``0`` shows every level."""
        return int(self._state.get_float(self._rank_key, 0.0))

    def set_text(self, text: str) -> None:
        """Store the filter text."""
        self._state.set(self._text_key, text)

    def set_min_rank(self, rank: int) -> None:
        """Store the lowest level rank shown."""
        self._state.set(self._rank_key, float(rank))

    def visible(self, lines: LogLines) -> Sequence[int]:
        """Return the indices of the ``lines`` that match, oldest first.

        A line matches when its text contains the filter text, ignoring case,
        and its level is at least the minimum. With neither filter set every
        line is visible and no scan runs.
        """
        text, rank = self.text, self.min_rank
        if not text and rank == 0:
            return range(len(lines))
        memo = self._state.get(self._memo_key)
        if isinstance(memo, _Memo) and memo.answers(lines, text, rank):
            return memo.indices
        indices = self._computed(memo, lines, text, rank)
        self._state.set(self._memo_key, _Memo(lines, text, rank, indices))
        return indices

    @staticmethod
    def _computed(memo: object, lines: LogLines, text: str, rank: int) -> Sequence[int]:
        """Return the matches, scanning only lines the memo has not already judged."""
        growth = None
        if isinstance(memo, _Memo) and memo.same_filter(text, rank):
            growth = LogGrowth.between(memo.lines, lines)
        if growth is None or not isinstance(memo, _Memo):
            return LogFilter._scan(lines, range(len(lines)), text, rank)
        kept = [
            index - growth.trimmed for index in memo.indices if index >= growth.trimmed
        ]
        return kept + LogFilter._scan(
            lines, range(growth.first_new, len(lines)), text, rank
        )

    @staticmethod
    def _scan(lines: LogLines, positions: range, text: str, rank: int) -> list[int]:
        """Return the positions whose line matches the filter."""
        needle = text.lower()
        return [
            index
            for index in positions
            if lines[index].rank >= rank and needle in lines[index].text.lower()
        ]
