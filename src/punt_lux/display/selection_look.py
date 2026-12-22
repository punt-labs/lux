"""SelectionLook -- the border that tells the selected tile from the others."""

from __future__ import annotations

from types import TracebackType
from typing import Any, ClassVar, Self, final

__all__ = ["SelectionLook"]


@final
class SelectionLook:
    """Push a bright border for the selected tile and a dim one for the others.

    Used as a context manager around the tile's ``begin``: the style entries pushed
    on entry are popped on exit.
    """

    _SELECTED: ClassVar[tuple[float, float, float, float]] = (0.2, 0.8, 1.0, 1.0)
    _OTHER: ClassVar[tuple[float, float, float, float]] = (0.35, 0.35, 0.35, 0.67)
    _BORDER_SIZE: ClassVar[float] = 2.0

    _imgui: Any  # imgui_bundle ships no type stubs
    _is_selected: bool
    __slots__ = ("_imgui", "_is_selected")

    def __new__(cls, imgui: Any, *, is_selected: bool) -> Self:
        """Build a look that paints through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._is_selected = is_selected
        return self

    def __enter__(self) -> None:
        imgui = self._imgui
        colour = self._SELECTED if self._is_selected else self._OTHER
        imgui.push_style_color(imgui.Col_.border.value, colour)
        imgui.push_style_var(
            imgui.StyleVar_.window_border_size.value, self._BORDER_SIZE
        )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var()
        self._imgui.pop_style_color()
