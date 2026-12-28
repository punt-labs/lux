"""The faces the Display draws text in: loading them, changing them, their size."""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.font_atlas import FontAtlas, FontRejectedError
from punt_lux.display.loaded_face import LoadedFace
from punt_lux.display.point_size import PointSize

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from types import TracebackType

    from imgui_bundle import imgui

    from punt_lux.display.interface_face import InterfaceFace
    from punt_lux.display.typeface import FaceFiles, FontFile

logger = logging.getLogger(__name__)
__all__ = ["FontLoader"]
# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter keeps stems crisp
# where the font's native hinting blurs them at this size.
_FORCE_AUTO_HINT = 1 << 2
_LOAD_COLOR = 1 << 8  # draws a face that has colours, such as the emoji, in them


class _BoldFace:
    """Draw a ``with`` block in the bold of the face in force, at the size in force."""

    __slots__ = ("_is_pushed",)

    _is_pushed: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_pushed = False
        return self

    def __enter__(self) -> None:
        from imgui_bundle import imgui

        if FontLoader.face is not None:
            imgui.push_font(FontLoader.face.bold, 0.0)  # keeps the size
            self._is_pushed = True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        from imgui_bundle import imgui

        if self._is_pushed:
            imgui.pop_font()
            self._is_pushed = False


@final
class FontLoader:
    """The one owner of the interface's fonts in ImGui's atlas.

    The atlas belongs to the process, so what is loaded is held on the class,
    where drawing code reads it.
    """

    __slots__ = ()
    _FONTS: ClassVar[Path] = Path(__file__).parent / "fonts"
    # The arrows, check marks and mathematics Inter lacks.
    SYMBOLS: ClassVar[Path] = _FONTS / "dejavu" / "DejaVu-Regular.ttf"
    ICONS: ClassVar[Path] = _FONTS / "nerd_symbols" / "SymbolsNerdFontMono-Regular.ttf"
    EMOJI: ClassVar[Path] = _FONTS / "twemoji" / "Twemoji.Mozilla.ttf"
    # Behind every face. ImGui takes a character from the first that has it, and
    # DejaVu has some emoji in one colour, so the emoji come before it.
    _BUNDLED: ClassVar[tuple[Path, ...]] = (EMOJI, SYMBOLS, ICONS)
    # Behind the system's own symbols: signs such as a warning, a gear and a pause.
    SIGNS: ClassVar[tuple[Path, ...]] = (
        _FONTS / "noto_symbols" / "NotoSansSymbols2-Regular.ttf",
        _FONTS / "noto_symbols" / "NotoSansSymbols-Regular.ttf",
    )
    # Icons and emoji fill a line, so they shrink to clear a button's border. The
    # signs are small beside the letters, so they grow.
    _SCALES: ClassVar[dict[Path, float]] = {
        ICONS: 0.9,
        EMOJI: 0.9,
        **dict.fromkeys(SIGNS, 1.35),
    }
    # Symbols, which Linux gets from SIGNS, then mathematical alphanumerics: the
    # first installed of each.
    _FALLBACKS: ClassVar[dict[str, tuple[tuple[str, ...], ...]]] = {
        "Darwin": (
            ("/System/Library/Fonts/Apple Symbols.ttf",),
            (
                "/System/Library/Fonts/Supplemental/STIXTwoMath.otf",
                "/Library/Fonts/STIXTwoMath.otf",
            ),
        ),
        "Linux": (
            (
                "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
                "/usr/share/fonts/noto/NotoSansMath-Regular.ttf",
            ),
        ),
    }

    # PY-TS-14 OK: None until a window has an atlas to load into.
    face: ClassVar[LoadedFace | None] = None
    code: ClassVar[imgui.ImFont | None] = None  # markdown's code; same None
    # What ``size`` is when nobody has chosen.
    default_size: ClassVar[float] = PointSize.INTERFACE.pixels
    size: ClassVar[float] = default_size  # pixels, before the desktop's scale

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def clear(cls) -> None:
        """Forget what an earlier window loaded: it went with that window's atlas."""
        cls.face = None
        cls.code = None

    @classmethod
    def wear(cls, face: InterfaceFace) -> None:
        """Draw the interface in ``face`` from here on, and release the old face.

        Call it between frames: ImGui holds the current font while one is painted.
        A face that cannot be loaded whole changes nothing.

        Raises:
            FileNotFoundError: this machine does not have ``face``.
            FontRejectedError: one of its files is not a font ImGui can read.
        """
        from imgui_bundle import imgui

        family = face.files
        for style in family.missing():
            logger.warning("%s is missing; drawing in its nearest style", style.path)
        added = cls._add_face(family.installed())
        worn, cls.face = cls.face, added
        imgui.get_io().font_default = added.regular
        if worn is not None:
            worn.release()
        logger.info("interface font: %s", family.regular.path)

    @classmethod
    def load_code(cls) -> None:
        """Add markdown's code face; without one rich_md keeps its own."""
        cls.code = cls._code_font()

    @classmethod
    def _add_face(cls, files: FaceFiles) -> LoadedFace:
        """Add all four styles, or none and raise ``FontRejectedError``."""
        from imgui_bundle import imgui

        bundled = (*cls._BUNDLED, *cls.SIGNS)
        # Only running text needs the large symbol fonts the system has.
        plan = (
            (files.regular, (*cls._BUNDLED, *cls._system_symbols(), *cls.SIGNS)),
            (files.bold, bundled),
            (files.italic, bundled),
            (files.bold_italic, bundled),
        )
        added: list[imgui.ImFont] = []
        try:
            for file, symbols in plan:
                added.append(cls._add(file, symbols))
        except FontRejectedError:
            for font in added:
                imgui.get_io().fonts.remove_font(font)
            raise
        return LoadedFace(*added)

    @classmethod
    def resize(cls, points: float) -> None:
        """Draw the interface at ``points``; call it between frames.

        ImGui takes the size as the height of a line, so letters are smaller than
        the same number of points in print.
        """
        from imgui_bundle import imgui

        cls.size = PointSize.to_pixels(points)
        imgui.get_style().font_size_base = cls.size

    @classmethod
    def in_force(cls) -> tuple[LoadedFace | None, float]:
        """Return the face and size text is drawn in; it differs when either does."""
        return cls.face, cls.size

    @staticmethod
    def header_face() -> AbstractContextManager[None]:
        """Draw what follows in the interface's bold, or unchanged without one."""
        return _BoldFace()

    @classmethod
    def _add(
        cls, file: FontFile, merged: tuple[Path, ...], hinting: int = _FORCE_AUTO_HINT
    ) -> imgui.ImFont:
        """Add ``file`` to the atlas with the glyphs of ``merged`` behind its own."""
        from imgui_bundle import imgui

        atlas = FontAtlas(imgui.get_io().fonts)
        config = imgui.ImFontConfig()
        config.font_no = file.index
        config.extra_size_scale = file.enlarge
        config.font_loader_flags = hinting
        font = atlas.add_file(str(file.path), cls.size, config)
        for path in merged:
            extra = imgui.ImFontConfig()
            extra.merge_mode = True
            extra.font_loader_flags = hinting | _LOAD_COLOR
            extra.extra_size_scale = cls._SCALES.get(path, 1.0)
            try:
                atlas.add_file(str(path), cls.size, extra)
            except FontRejectedError as exc:
                logger.warning("%s; its symbols are not drawn", exc)
        return font

    @classmethod
    def _code_font(cls) -> imgui.ImFont | None:
        """Return the monospace face of markdown code, or ``None`` without one."""
        import imgui_bundle

        from punt_lux.display.typeface import FontFile

        assets = Path(imgui_bundle.__path__[0]) / "assets" / "fonts"
        file = FontFile(assets / "Inconsolata-Medium.ttf")
        if not file.is_installed:
            return None
        try:
            # The auto-hinter would narrow this face's columns.
            return cls._add(file, (*cls._BUNDLED, *cls.SIGNS), hinting=0)
        except FontRejectedError as exc:
            logger.warning("%s; markdown code keeps its own font", exc)
            return None

    @classmethod
    def _system_symbols(cls) -> tuple[Path, ...]:
        """Return the first installed font of each fallback group."""
        groups = cls._FALLBACKS.get(platform.system(), cls._FALLBACKS["Linux"])
        found = (
            next((path for path in map(Path, group) if path.is_file()), None)
            for group in groups
        )
        return tuple(path for path in found if path is not None)
