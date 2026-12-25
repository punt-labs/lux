"""PlotInk -- a plot in the worn palette, straight on the frame."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, ClassVar, Self, final

import numpy as np

from punt_lux.display.theme.palette import Palette
from punt_lux.display.theme.worn_palette import WornPalette

__all__ = ["PlotInk"]


@final
class PlotInk:
    """Draw series in the palette's series colours, with no panel."""

    _CLEAR: ClassVar[tuple[float, float, float, float]] = (0.0, 0.0, 0.0, 0.0)
    _worn: ClassVar[int] = -1

    _imgui: Any  # imgui_bundle ships no type stubs
    _implot: Any  # the same
    __slots__ = ("_imgui", "_implot")

    def __new__(cls, imgui: Any, implot: Any) -> Self:
        """Build the ink of plots painted through ``imgui`` and ``implot``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._implot = implot
        return self

    @contextmanager
    def worn(self) -> Generator[None]:
        """Hold around one plot."""
        imgui, implot = self._imgui, self._implot
        colormap = self._colormap(WornPalette.current())
        if colormap != PlotInk._worn:
            # ImPlot keeps the colour a series was first drawn in. Forgetting it
            # also forgets the legend's size for a frame, so only on a change.
            implot.bust_color_cache()
            PlotInk._worn = colormap
        implot.push_colormap(colormap)
        implot.push_style_color(implot.Col_.frame_bg.value, self._CLEAR)
        implot.push_style_color(implot.Col_.plot_bg.value, self._CLEAR)
        implot.push_style_color(implot.Col_.plot_border.value, self._CLEAR)
        implot.push_style_color(implot.Col_.legend_border.value, self._CLEAR)
        imgui.push_style_var(imgui.StyleVar_.frame_border_size.value, 0.0)
        try:
            yield
        finally:
            imgui.pop_style_var()
            implot.pop_style_color(4)
            implot.pop_colormap()

    def _colormap(self, palette: Palette) -> int:
        """Return the series colours of ``palette``, adding them on first use."""
        series = palette.series
        name = "lux" + "".join(f"-{c.bytes[0]:02x}{c.bytes[1]:02x}" for c in series)
        implot = self._implot
        found = int(implot.get_colormap_index(name))
        if found >= 0:
            return found
        colours = np.array([c.as_tuple() for c in series], dtype=np.float32)
        return int(implot.add_colormap(name, colours))
