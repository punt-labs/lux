"""FontAtlas -- adds font files to ImGui's atlas, and says when one is refused."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

if TYPE_CHECKING:
    from imgui_bundle import imgui

__all__ = ["FontAtlas", "FontRejectedError"]


class FontRejectedError(Exception):
    """ImGui could not load a font file."""


@final
class FontAtlas:
    """ImGui's atlas, with one answer for a file it cannot load.

    ImGui raises for a file it cannot read and returns nothing for one that is not
    a font. The atlas is usable after either.
    """

    _fonts: imgui.ImFontAtlas
    __slots__ = ("_fonts",)

    def __new__(cls, fonts: imgui.ImFontAtlas) -> Self:
        self = super().__new__(cls)
        self._fonts = fonts
        return self

    def add_file(
        self, path: str, size: float, config: imgui.ImFontConfig
    ) -> imgui.ImFont:
        """Add the font file at ``path``; raise ``FontRejectedError`` if refused."""
        try:
            added = self._fonts.add_font_from_file_ttf(path, size, config)
        except RuntimeError as error:
            msg = f"cannot load font file {path}"
            raise FontRejectedError(msg) from error
        # the stub promises a font, but a corrupt file gets None
        face = cast("imgui.ImFont | None", added)
        if face is None:
            msg = f"not a font file: {path}"
            raise FontRejectedError(msg)
        return face

    def add_read(self, config: imgui.ImFontConfig) -> None:
        """Add a font whose bytes ``config`` already holds."""
        self._fonts.add_font(config)
