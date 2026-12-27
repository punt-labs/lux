"""The faces the Display draws text in: loading them, changing them, their size."""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.loaded_face import LoadedFace
from punt_lux.display.settings import INTERFACE_SIZE

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from types import TracebackType

    from imgui_bundle import imgui

    from punt_lux.display.interface_face import FontFile, InterfaceFace

logger = logging.getLogger(__name__)
__all__ = ["FontLoader"]
# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter keeps stems crisp
# where the font's native hinting blurs them at this size.
_FORCE_AUTO_HINT = 1 << 2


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
    # Symbols, then mathematical alphanumerics: the first installed of each.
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
                "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
                "/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf",
            ),
            (
                "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
                "/usr/share/fonts/noto/NotoSansMath-Regular.ttf",
            ),
        ),
    }

    # PY-TS-14 OK: None until a window has an atlas to load into.
    face: ClassVar[LoadedFace | None] = None
    code: ClassVar[imgui.ImFont | None] = None  # markdown's code; same None
    size: ClassVar[float]  # pixels, before the desktop's scale
    default_size: ClassVar[float]  # what ``size`` is when nobody has chosen

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def pixels(points: float) -> float:
        """Return ``points`` in pixels: 72 to the inch on macOS, 96 elsewhere."""
        return points if platform.system() == "Darwin" else points * 96.0 / 72.0

    @classmethod
    def load(cls, face: InterfaceFace) -> None:
        """Fill an empty atlas: ``face``, markdown's code face, the terminal's."""
        cls.face = None  # whatever an earlier window loaded went with its atlas
        cls.wear(face)
        cls.code = cls._load_code()
        cls._load_terminal_font()

    @classmethod
    def wear(cls, face: InterfaceFace) -> None:
        """Draw the interface in ``face`` from here on, and release the old face.

        Call it between frames: ImGui holds the current font while one is painted.
        """
        from imgui_bundle import imgui

        try:
            files = face.files
        except FileNotFoundError as exc:
            logger.error("%s -- keeping the font in use", exc)
            return
        worn = cls.face
        # Only running text needs the large symbol fonts the system has.
        cls.face = LoadedFace(
            regular=cls._add(files.regular, (cls.SYMBOLS, *cls._system_symbols())),
            bold=cls._add(files.bold, (cls.SYMBOLS,)),
            italic=cls._add(files.italic, (cls.SYMBOLS,)),
            bold_italic=cls._add(files.bold_italic, (cls.SYMBOLS,)),
        )
        imgui.get_io().font_default = cls.face.regular
        if worn is not None:
            worn.release()
        logger.info("interface font: %s", files.regular.path)

    @classmethod
    def resize(cls, points: float) -> None:
        """Draw the interface at ``points``; call it between frames.

        ImGui takes the size as the height of a line, so letters are smaller than
        the same number of points in print.
        """
        from imgui_bundle import imgui

        cls.size = cls.pixels(points)
        imgui.get_style().font_size_base = cls.size

    @staticmethod
    def header_face() -> AbstractContextManager[None]:
        """Draw what follows in the interface's bold, or unchanged without one."""
        return _BoldFace()

    @staticmethod
    def _add(
        file: FontFile, merged: tuple[Path, ...], hinting: int = _FORCE_AUTO_HINT
    ) -> imgui.ImFont:
        """Add ``file`` to the atlas with the glyphs of ``merged`` behind its own."""
        from imgui_bundle import imgui

        atlas = imgui.get_io().fonts
        config = imgui.ImFontConfig()
        config.font_no = file.index
        config.extra_size_scale = file.enlarge
        config.font_loader_flags = hinting
        font = atlas.add_font_from_file_ttf(str(file.path), FontLoader.size, config)
        for path in merged:
            if not path.is_file():
                logger.warning("symbol font %s is missing", path)
                continue
            extra = imgui.ImFontConfig()
            extra.merge_mode = True
            extra.font_loader_flags = hinting
            atlas.add_font_from_file_ttf(str(path), FontLoader.size, extra)
        return font

    @classmethod
    def _load_code(cls) -> imgui.ImFont | None:
        """Add the monospace face of markdown code; ``None`` leaves rich_md its own."""
        import imgui_bundle

        from punt_lux.display.interface_face import FontFile

        assets = Path(imgui_bundle.__path__[0]) / "assets" / "fonts"
        file = FontFile(assets / "Inconsolata-Medium.ttf")
        if not file.is_installed:
            return None
        # The auto-hinter would narrow this face's columns.
        return cls._add(file, (cls.SYMBOLS,), hinting=0)

    @staticmethod
    def _load_terminal_font() -> None:
        from punt_lux.display.terminal.font import TerminalFont

        TerminalFont.load()

    @classmethod
    def _system_symbols(cls) -> tuple[Path, ...]:
        """Return the first installed font of each fallback group."""
        groups = cls._FALLBACKS.get(platform.system(), cls._FALLBACKS["Linux"])
        found = (
            next((path for path in map(Path, group) if path.is_file()), None)
            for group in groups
        )
        return tuple(path for path in found if path is not None)


FontLoader.default_size = FontLoader.pixels(INTERFACE_SIZE.default)
FontLoader.size = FontLoader.default_size
