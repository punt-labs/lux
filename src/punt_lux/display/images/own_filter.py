"""OwnFilter -- draw a picture with the filter set on its own texture."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from imgui_bundle import imgui

__all__ = ["OwnFilter"]


@final
class OwnFilter:
    """Let the textures drawn inside keep their own filter, mipmaps included.

    The backend binds a plain linear sampler over every texture, which skips
    pixels of a shrunk picture.  A backend that cannot switch it off draws as
    before.
    """

    _draw: imgui.ImDrawList
    __slots__ = ("_draw",)

    def __new__(cls, draw: imgui.ImDrawList) -> Self:
        self = super().__new__(cls)
        self._draw = draw
        return self

    def __enter__(self) -> None:
        if self._draw.can_set_sampler_from_tex():
            self._draw.set_sampler_from_tex()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._draw.can_set_sampler_from_tex():
            self._draw.reset_render_state()
