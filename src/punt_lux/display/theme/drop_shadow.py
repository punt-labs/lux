"""DropShadow -- the soft shadow under a floating frame, menu or modal."""

from __future__ import annotations

from typing import Any, ClassVar, Self, final

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette

__all__ = ["DropShadow"]


@final
class DropShadow:
    """Paint a shadow around the current window of ``imgui``, outside its rect.

    Faint rounded rects of growing size add up to a soft edge. They sit a little
    low, so the shadow shows more below the window than above it.
    """

    # Half the blur, reached either way, and how far down the shadow sits.
    _FLOATING: ClassVar[tuple[float, float]] = (14.0, 8.0)  # floats and menus
    _MODAL: ClassVar[tuple[float, float]] = (20.0, 12.0)  # dialogs and modals
    _STEPS: ClassVar[int] = 12

    _imgui: Any  # imgui_bundle ships no type stubs
    _half_blur: float
    _drop: float
    __slots__ = ("_drop", "_half_blur", "_imgui")

    def __new__(cls, imgui: Any, shape: tuple[float, float] = _FLOATING) -> Self:
        """Build a shadow painted through ``imgui``, of a float unless shaped."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._half_blur, self._drop = shape
        return self

    @classmethod
    def for_modal(cls, imgui: Any) -> Self:
        """Build the deeper shadow of dialogs and modals."""
        return cls(imgui, cls._MODAL)

    def paint(self) -> None:
        """Draw the shadow. Call inside the window that casts it."""
        imgui = self._imgui
        origin, size = imgui.get_window_pos(), imgui.get_window_size()
        left, top = origin.x, origin.y
        right, bottom = left + size.x, top + size.y
        blur, drop = Scale.px(self._half_blur), Scale.px(self._drop)
        far = blur + drop
        # Four bands around the window, so nothing is painted over its content.
        bands = (
            (left - far, top - far, right + far, top),
            (left - far, bottom, right + far, bottom + far),
            (left - far, top, left, bottom),
            (right, top, right + far, bottom),
        )
        shade = WornPalette.current().shadow
        # Each rect's alpha, so that all of them stacked come to the shade's.
        step_alpha = 1.0 - (1.0 - shade.alpha) ** (1.0 / self._STEPS)
        faint = imgui.get_color_u32(shade.faded(step_alpha).as_tuple())
        draw = imgui.get_window_draw_list()
        for x0, y0, x1, y1 in bands:
            draw.push_clip_rect(
                imgui.ImVec2(x0, y0),
                imgui.ImVec2(x1, y1),
                intersect_with_current_clip_rect=False,
            )
            for step in range(1, self._STEPS + 1):
                spread = blur * (2.0 * step / self._STEPS - 1.0)
                draw.add_rect_filled(
                    imgui.ImVec2(left - spread, top - spread + drop),
                    imgui.ImVec2(right + spread, bottom + spread + drop),
                    faint,
                    max(spread, 0.0),
                )
            draw.pop_clip_rect()
