"""VertexInk -- repaint what a library drew in a colour it offers no setting for."""

from __future__ import annotations

import ctypes
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, Self, final

import numpy as np

if TYPE_CHECKING:
    from numpy.typing import NDArray

__all__ = ["VertexInk"]


@final
class VertexInk:
    """Replace colours among a draw list's vertices, keeping each one's alpha."""

    _RGB: int = 0x00FFFFFF
    _ALPHA: int = 0xFF000000
    _VERTEX_BYTES: int = 20

    _imgui: Any  # imgui_bundle ships no type stubs
    _inks: Mapping[int, int]
    __slots__ = ("_imgui", "_inks")

    def __new__(cls, imgui: Any, inks: Mapping[int, int]) -> Self:
        """Build the ink that turns each packed colour key into its value."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._inks = inks
        return self

    def repaint(self, draw: Any, start: int) -> None:
        """Repaint the vertices of ``draw`` from index ``start`` on."""
        colours = self._colours(draw, start)
        drawn = colours.copy()
        for old, new in self._inks.items():
            found = (drawn & self._RGB) == (old & self._RGB)
            colours[found] = (drawn[found] & self._ALPHA) | (new & self._RGB)

    def erase(self, draw: Any, washes: Iterable[int]) -> None:
        """Make each faint wash in ``draw`` see-through.

        A wash is matched by colour and by an alpha no higher than its own, so
        solid text in the same colour stays.
        """
        colours = self._colours(draw, 0)
        for wash in washes:
            faint = (colours & self._ALPHA) <= (wash & self._ALPHA)
            found = ((colours & self._RGB) == (wash & self._RGB)) & faint
            colours[found] &= self._RGB

    def _colours(self, draw: Any, start: int) -> NDArray[np.uint32]:
        """Return a writable view of the packed colours from vertex ``start`` on."""
        imgui = self._imgui
        count = draw.vtx_buffer.size()
        # The view reads ImDrawVert as five 4-byte words; a build that lays it
        # out otherwise keeps the library's colours rather than be overwritten.
        if count <= start or imgui.VERTEX_SIZE != self._VERTEX_BYTES:
            return np.empty(0, dtype=np.uint32)
        stride = imgui.VERTEX_SIZE // 4
        words = (ctypes.c_uint32 * (count * stride)).from_address(
            draw.vtx_buffer.data_address()
        )
        # ImDrawVert is position, texture position, then the packed colour.
        return np.ctypeslib.as_array(words)[start * stride + 4 :: stride]
