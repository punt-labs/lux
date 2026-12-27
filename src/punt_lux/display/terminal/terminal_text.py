"""TerminalText -- the face and size the person chose for terminals."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.chosen_font import ChosenFont
from punt_lux.display.point_steps import PointSteps
from punt_lux.display.settings import TERMINAL_FACE, TERMINAL_SIZE
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.terminal_face import TerminalFace

if TYPE_CHECKING:
    from punt_lux.display.settings import SettingsStore

__all__ = ["TerminalText"]


@final
class TerminalText(ChosenFont[TerminalFace]):
    """Draw every terminal in the face and size chosen.

    A terminal measures its cell each time it is painted, so a new font gives it
    another number of columns and rows, and its program is told of them.
    """

    TEXT: ClassVar[str] = "terminal"
    __slots__ = ()

    @classmethod
    def from_store(cls, store: SettingsStore) -> Self:
        """Take both choices from ``store``."""
        size = PointSteps(store.choice(TERMINAL_SIZE), TERMINAL_SIZE)
        return cls(TerminalFace, store.choice(TERMINAL_FACE), size)

    def _start(self) -> None:
        TerminalFont.clear()

    def _wear(self, face: TerminalFace) -> None:
        TerminalFont.wear(face)

    def _resize(self, points: float) -> None:
        TerminalFont.resize(points)
