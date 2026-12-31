"""Where a document opens: at the heading it names, once."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["HeadingArrival"]


@dataclass(frozen=True, slots=True)
class _Request:
    """One request to start at a heading, and the frames still to honour it."""

    start_at: str
    text: str
    frames: int

    def asks(self, start_at: str, text: str) -> bool:
        """Report whether this is the request for ``start_at`` in ``text``."""
        return self.start_at == start_at and self.text == text


@final
class HeadingArrival:
    """Say when a document is to go to the heading it names, and when to let be."""

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    # A new document's height, its frame's fit and a fold each take a frame.
    _FRAMES: ClassVar[int] = 3

    def __new__(cls, state: WidgetState, elem_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{elem_id}{state.ARRIVAL_SUFFIX}"
        return self

    @property
    def is_spent(self) -> bool:
        """Report whether the frame just asked about was the request's last."""
        last: _Request | None = self._state.get(self._key)  # None: nothing asked
        return last is not None and not last.frames

    def is_due(self, start_at: str, text: str) -> bool:
        """Report whether the document is to be scrolled to ``start_at`` now.

        Ask once a painted frame. A request is new when the heading or the text
        differs from the last one, and is then due for a few frames.
        """
        if not start_at:
            self._state.discard(self._key)
            return False
        last: _Request | None = self._state.get(self._key)  # None: first painted
        if last is None or not last.asks(start_at, text):
            last = _Request(start_at, text, self._FRAMES)
        elif not last.frames:
            # Hold the newest copy of the text, so the next compare is one look.
            if last.text is not text:
                self._state.set(self._key, replace(last, text=text))
            return False
        self._state.set(self._key, replace(last, text=text, frames=last.frames - 1))
        return True
