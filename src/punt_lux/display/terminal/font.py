"""The fixed-width fonts terminals are drawn in: loading, changing and wearing them.

A terminal needs a strictly fixed-width face, and the interface's is
proportional. System faces are merged in for the characters a face lacks.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.font_atlas import FontAtlas, FontRejectedError
from punt_lux.display.point_size import PointSize
from punt_lux.display.terminal.fallback_fonts import FallbackFonts

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from types import TracebackType

    from punt_lux.display.terminal.terminal_face import TerminalFace

__all__ = ["TerminalFont"]

logger = logging.getLogger(__name__)

type _Style = tuple[bool, bool]  # whether the text is bold, and italic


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


@dataclass(frozen=True, slots=True)
class _LoadedFace:
    """A typeface in the atlas."""

    regular: imgui.ImFont
    styles: dict[_Style, _WornFace]
    struck_twice: frozenset[_Style]  # styles drawn in their light one's font
    line_height: float  # what ImGui is asked for, in ems of the size chosen

    @classmethod
    def add(
        cls, face: TerminalFace, atlas: FontAtlas, em: float, fallbacks: FallbackFonts
    ) -> Self:
        """Add every style of ``face``, or none.

        Raises:
            FileNotFoundError: this machine does not have ``face``.
            FontRejectedError: one of its files is not a font ImGui can read.
        """
        line_height = face.line_height()
        fonts: dict[_Style, imgui.ImFont] = {}
        styles = face.styles
        twice = frozenset(key for key, style in styles.items() if style.is_struck_twice)
        try:
            for (bold, italic), style in styles.items():
                if style.is_struck_twice:
                    continue
                path, size = str(style.file.path), em * line_height
                fonts[bold, italic] = atlas.add_file(path, size, style.config(em))
                fallbacks.merge(bold=bold)
        except FontRejectedError:
            # Last first: the first font owns the bytes the others share.
            for font in reversed(fonts.values()):
                imgui.get_io().fonts.remove_font(font)
            raise
        worn = {
            (bold, italic): _WornFace(
                fonts[bold and (bold, italic) not in twice, italic], 0.0
            )
            for bold, italic in styles
        }
        return cls(fonts[False, False], worn, twice, line_height)


@final
class TerminalFont:
    """The one owner of the terminal's fonts in ImGui's atlas.

    The atlas belongs to the process, so what is loaded is held on the class,
    where drawing code reads it. A face stays loaded once it has been chosen: the
    first one owns the bytes of the system faces that every face shares.
    """

    # The regular style. None when no face loaded; text then keeps the UI font.
    font: ClassVar[imgui.ImFont | None] = None
    size: ClassVar[float] = PointSize.TERMINAL.pixels  # what ImGui is asked for
    _em: ClassVar[float] = PointSize.TERMINAL.pixels
    _styles: ClassVar[dict[_Style, _WornFace]] = {}
    _struck_twice: ClassVar[frozenset[_Style]] = frozenset()
    _line_height: ClassVar[float] = 1.0  # of the face worn, in ems
    _loaded: ClassVar[dict[str, _LoadedFace]] = {}
    _fallbacks: ClassVar[FallbackFonts]  # set with the atlas, by ``clear``
    _BARE: ClassVar[_WornFace] = _WornFace(None, 0.0)
    _ONCE: ClassVar[tuple[float, ...]] = (0.0,)
    _STRIKE_SHIFT: ClassVar[float] = 1 / 24  # ems, as FreeType thickens a glyph

    @classmethod
    def clear(cls) -> None:
        """Begin with the empty atlas of a new window; the old one took its fonts."""
        cls.font, cls._styles, cls._loaded = None, {}, {}
        cls._share_fallbacks()

    @classmethod
    def wear(cls, face: TerminalFace) -> None:
        """Draw terminals in ``face`` from here on; call it between frames.

        A face that cannot be loaded whole changes nothing.

        Raises:
            FileNotFoundError: this machine does not have ``face``.
            FontRejectedError: one of its files is not a font ImGui can read.
        """
        if face.name not in cls._loaded:
            cls._loaded[face.name] = cls._load(face)
            logger.info("terminal font: %s", face.files.regular.path)
        worn = cls._loaded[face.name]
        cls.font, cls._styles = worn.regular, worn.styles
        cls._struck_twice = worn.struck_twice
        cls._line_height = worn.line_height
        cls._measure()

    @classmethod
    def resize(cls, points: float) -> None:
        """Draw terminals at ``points`` to the em; call it between frames."""
        cls._em = PointSize.to_pixels(points)
        cls._measure()

    @classmethod
    def worn(cls) -> AbstractContextManager[None]:
        """Draw a ``with`` block in the regular style, unchanged when it is missing.

        The size is the terminal's own, whatever the interface's. The desktop's
        scale still applies.
        """
        return _WornFace(cls.font, cls.size)

    @classmethod
    def styled(cls, *, bold: bool, italic: bool) -> AbstractContextManager[None]:
        """Draw a ``with`` block in one style, at the size worn."""
        return cls._styles.get((bold, italic), cls._BARE)

    @classmethod
    def strikes(cls, *, bold: bool, italic: bool) -> tuple[float, ...]:
        """Return how far along to draw such text, once for each strike.

        There are two when the face has no bold and Lux makes one. They are a
        whole number of device pixels apart, so the second is as sharp.
        """
        if (bold, italic) not in cls._struck_twice:
            return cls._ONCE
        density = imgui.get_io().display_framebuffer_scale.x
        return (0.0, max(1, round(cls._em * density * cls._STRIKE_SHIFT)) / density)

    @classmethod
    def _load(cls, face: TerminalFace) -> _LoadedFace:
        atlas = FontAtlas(imgui.get_io().fonts)
        em = PointSize.TERMINAL.pixels  # any would do: ImGui draws at every size
        try:
            return _LoadedFace.add(face, atlas, em, cls._fallbacks)
        except FontRejectedError:
            if not cls._loaded:  # the shared bytes went with the refused face
                cls._share_fallbacks()
            raise

    @classmethod
    def _share_fallbacks(cls) -> None:
        atlas = FontAtlas(imgui.get_io().fonts)
        cls._fallbacks = FallbackFonts(atlas, PointSize.TERMINAL.pixels)

    @classmethod
    def _measure(cls) -> None:
        cls.size = cls._em * cls._line_height
