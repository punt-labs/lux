"""LinkInk -- markdown links in the palette's link colour."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, Self, final

from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.display.vertex_ink import VertexInk

__all__ = ["LinkInk"]


@final
class LinkInk:
    """Recolour the links rich_md draws.

    It derives their colour from the text colour and offers no setting, so the
    vertices drawn in that colour are repainted afterwards.
    """

    _imgui: Any  # imgui_bundle ships no type stubs
    _rich_md: Any  # the same
    __slots__ = ("_imgui", "_rich_md")

    def __new__(cls, imgui: Any, rich_md: Any) -> Self:
        """Build the ink of links ``rich_md`` draws through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._rich_md = rich_md
        return self

    @contextmanager
    def over(self) -> Generator[None]:
        """Hold around one markdown render into the current window."""
        imgui = self._imgui
        draw = imgui.get_window_draw_list()
        start = draw.vtx_buffer.size()
        yield
        ink = WornPalette.current().link.as_tuple()
        drawn = imgui.color_convert_float4_to_u32(self._rich_md.link_color())
        wanted = imgui.color_convert_float4_to_u32(imgui.ImVec4(*ink))
        VertexInk(imgui, {drawn: wanted}).repaint(draw, start)
