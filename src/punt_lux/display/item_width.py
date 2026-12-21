"""A fixed input width for the body of a frame that sizes to its content."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.frame_presentation import FramePresentation

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["ItemWidth"]


@final
class ItemWidth:
    """Push 16 ems as the item width for a content-fit frame; pop it on exit."""

    EMS: ClassVar[float] = 16.0

    _imgui: Any  # ImGui has no type stubs for the scripted stand-in
    _is_fitting: bool
    __slots__ = ("_imgui", "_is_fitting")

    def __new__(cls, frame: Frame, imgui: Any) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._is_fitting = FramePresentation.is_content_fit(frame)
        return self

    def __enter__(self) -> None:
        if self._is_fitting:
            self._imgui.push_item_width(self._imgui.get_font_size() * self.EMS)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._is_fitting:
            self._imgui.pop_item_width()
