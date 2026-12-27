"""The terminal's monospace font: JetBrains Mono, bundled with Lux.

A terminal needs a strictly fixed-width face, and the interface's is
proportional. Its four faces ship in the package, so a terminal looks the same
on every machine. System faces are merged in for the characters it lacks.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Final, Self, final

from imgui_bundle import imgui

from punt_lux.display.point_size import PointSize
from punt_lux.display.terminal.fallback_fonts import FallbackFonts
from punt_lux.display.terminal.font_atlas import FontAtlas, FontRejectedError

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from types import TracebackType

__all__ = ["TerminalFont"]

logger = logging.getLogger(__name__)

_FACES: Final = Path(__file__).parents[1] / "fonts/jetbrains_mono"


class _WornFace:
    """Push a face for a ``with`` block when there is one; pop it on the way out.

    Entered for every run of text, where a generator would cost far more.
    """

    # None when the face did not load; the block then keeps the current font.
    _face: imgui.ImFont | None
    _size: float  # 0.0 keeps the size in use
    __slots__ = ("_face", "_size")

    def __new__(
        cls,
        face: imgui.ImFont | None,  # PY-TS-14 OK: None when it did not load
        size: float,
    ) -> Self:
        self = super().__new__(cls)
        self._face = face
        self._size = size
        return self

    def __enter__(self) -> None:
        if self._face is not None:
            imgui.push_font(self._face, self._size)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._face is not None:
            imgui.pop_font()


@final
class TerminalFont:
    """Loads the terminal's four faces into the atlas once, and wears them."""

    # Whether the text is bold, and italic.
    FILES: ClassVar[dict[tuple[bool, bool], Path]] = {
        (False, False): _FACES / "JetBrainsMono-Regular.ttf",
        (True, False): _FACES / "JetBrainsMono-Bold.ttf",
        (False, True): _FACES / "JetBrainsMono-Italic.ttf",
        (True, True): _FACES / "JetBrainsMono-BoldItalic.ttf",
    }
    LINE_HEIGHT: ClassVar[float] = 1.32  # ascent plus descent of the faces, in ems
    # The regular face. None when it did not load; text then keeps the UI font.
    font: ClassVar[imgui.ImFont | None] = None
    _styled: ClassVar[dict[tuple[bool, bool], imgui.ImFont]] = {}
    # ImGui sizes a face by its line height, and points name its em.
    size: ClassVar[float] = PointSize.TERMINAL.pixels * LINE_HEIGHT

    @classmethod
    def load(cls) -> None:
        """Add the faces to ImGui's atlas. Call from the font-loading callback."""
        cls.font, cls._styled = None, {}
        atlas = FontAtlas(imgui.get_io().fonts)
        fallbacks = FallbackFonts(atlas, PointSize.TERMINAL.pixels)
        regular, *styled = cls.FILES.items()
        try:
            cls.font = cls._add(atlas, regular[1], fallbacks, bold=False)
        except FontRejectedError as error:
            logger.warning("terminal text uses the UI font: %s", error)
            return
        for (bold, italic), path in styled:
            try:
                cls._styled[bold, italic] = cls._add(atlas, path, fallbacks, bold=bold)
            except FontRejectedError as error:
                logger.warning("terminal text uses the regular face: %s", error)

    @classmethod
    def _add(
        cls, atlas: FontAtlas, path: Path, fallbacks: FallbackFonts, *, bold: bool
    ) -> imgui.ImFont:
        face = atlas.add_file(str(path), cls.size, imgui.ImFontConfig())
        merged = fallbacks.merge(bold=bold)
        logger.info("terminal font: %s + %d fallbacks", path.name, merged)
        return face

    @classmethod
    def worn(cls) -> AbstractContextManager[None]:
        """Draw a ``with`` block in the regular face, unchanged when it is missing.

        The interface zoom is divided out: ImGui multiplies every font by it, and
        the terminal keeps its own size. The desktop's scale still applies.
        """
        if cls.font is None:
            return _WornFace(None, 0.0)
        return _WornFace(cls.font, cls.size / imgui.get_style().font_scale_main)

    @classmethod
    def styled(cls, *, bold: bool, italic: bool) -> AbstractContextManager[None]:
        """Draw a ``with`` block in the face for such text, at the size worn."""
        return _WornFace(cls._styled.get((bold, italic)), 0.0)
