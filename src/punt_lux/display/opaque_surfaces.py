"""The colours that paint a frame's own surfaces, and what makes them opaque."""

from __future__ import annotations

from typing import Any, ClassVar, final


@final
class OpaqueSurfaces:
    """Make every colour a frame paints itself with fully opaque.

    ImGui's themes leave these a little translucent, so a frame stacked over
    another lets its content show through. A frame that sets ``no_background``
    stays transparent by its window flag, not by these colours.
    """

    _NAMES: ClassVar[tuple[str, ...]] = (
        "window_bg",
        "title_bg",
        "title_bg_active",
        "title_bg_collapsed",
        "menu_bar_bg",
        "popup_bg",
    )

    @classmethod
    def apply(cls, imgui: Any) -> None:
        """Set the alpha of each surface colour in the live style to 1.0."""
        style = imgui.get_style()
        for name in cls._NAMES:
            style.color_(getattr(imgui.Col_, name)).w = 1.0
