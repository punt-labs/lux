"""CellText -- the glyphs of a run, each held to its own cell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.run_pieces import RunPieces

if TYPE_CHECKING:
    from punt_lux.display.terminal.model import Run

__all__ = ["CellText"]

_BOLD_OFFSET = 0.6  # px; double-strike until a bold face is loaded


class CellText:
    """Write runs into cells."""

    _pieces: RunPieces
    __slots__ = ("_pieces",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._pieces = RunPieces()
        return self

    def draw(
        self, dl: imgui.ImDrawList, cell_w: float, at: ImVec2, ink: int, run: Run
    ) -> None:
        """Draw the text of ``run`` with its first cell at ``at``.

        Painted cells have no glyphs.
        """
        if run.painted:
            return
        pieces = tuple(self._pieces.of(run, cell_w))
        for strike in (0.0, _BOLD_OFFSET) if run.bold else (0.0,):
            for first, piece, fit in pieces:
                left = ImVec2(at.x + strike + first * cell_w, at.y)
                fit.draw(dl, left, ink, piece)
