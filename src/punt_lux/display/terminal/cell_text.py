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
            for along in TerminalFont.strikes(bold=run.bold, italic=run.italic):
                start = len(dl.vtx_buffer) if along else 0
                for first, piece, fit in self._pieces.of(run, cell_w):
                    fit.draw(dl, ImVec2(at.x + first * cell_w, at.y), ink, piece)
                if along:
                    self._move(dl, start, along)

    @staticmethod
    def _move(dl: imgui.ImDrawList, start: int, along: float) -> None:
        """Move what was drawn since vertex ``start`` to the right.

        ImGui begins text on a whole screen unit, so less than one has to be
        added to what it drew.
        """
        nowhere, there = ImVec2(0.0, 0.0), ImVec2(along, 0.0)
        end = len(dl.vtx_buffer)
        imgui.internal.shade_verts_transform_pos(dl, start, end, nowhere, 1, 0, there)
