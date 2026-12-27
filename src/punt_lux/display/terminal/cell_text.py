"""CellText -- the glyphs of a run, each held to its own cell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.run_pieces import RunPieces

if TYPE_CHECKING:
    from punt_lux.display.terminal.model import Run

__all__ = ["CellText"]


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
        with TerminalFont.styled(bold=run.bold, italic=run.italic):
            for first, piece, fit in self._pieces.of(run, cell_w):
                fit.draw(dl, ImVec2(at.x + first * cell_w, at.y), ink, piece)
