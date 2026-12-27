"""Discover Unicode fonts and load the Display's shared and terminal atlases."""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from imgui_bundle import imgui

logger = logging.getLogger(__name__)
__all__ = ["FontLoader"]
# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter keeps stems crisp
# where the font's native hinting blurs them at this size.
_FORCE_AUTO_HINT = 1 << 2


class _BoldFace:
    """Push a face for a ``with`` block when there is one; pop it on the way out."""

    __slots__ = ("_face",)

    _face: imgui.ImFont | None

    def __new__(cls, face: imgui.ImFont | None) -> Self:
        self = super().__new__(cls)
        self._face = face
        return self

    def __enter__(self) -> None:
        from imgui_bundle import imgui

        if self._face is not None:
            imgui.push_font(self._face, FontLoader.BODY_SIZE)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        from imgui_bundle import imgui

        if self._face is not None:
            imgui.pop_font()


@final
class FontLoader:
    """Atlas loading backed by platform-specific candidate groups."""

    __slots__ = ()
    # Interface text and markdown body: 10.5 pt, which is 14 px at Linux's 96 per
    # inch; macOS draws points as pixels, so it takes 13.
    BODY_SIZES: ClassVar[dict[str, float]] = {"Darwin": 13.0, "Linux": 14.0}
    BODY_SIZE: ClassVar[float] = BODY_SIZES.get(platform.system(), BODY_SIZES["Linux"])
    _FONTS: ClassVar[Path] = Path(__file__).parent / "fonts"
    # Inter, the interface and markdown face, and the DejaVu glyphs it lacks.
    INTER: ClassVar[Path] = _FONTS / "inter" / "Inter-Regular.ttf"
    SYMBOLS: ClassVar[Path] = _FONTS / "dejavu" / "DejaVu-Regular.ttf"
    BOLD: ClassVar[Path] = _FONTS / "inter" / "Inter-Bold.ttf"
    # The bold face of the interface, for table headers; None until loaded.
    bold: ClassVar[imgui.ImFont | None] = None
    # Primary, symbols, mathematical alphanumerics: first available in each.
    _CANDIDATES: ClassVar[dict[str, tuple[tuple[str, ...], ...]]] = {
        "Darwin": (
            (
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
            ),
            ("/System/Library/Fonts/Apple Symbols.ttf",),
            (
                "/System/Library/Fonts/Supplemental/STIXTwoMath.otf",
                "/Library/Fonts/STIXTwoMath.otf",
            ),
        ),
        "Linux": (
            (
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/TTF/DejaVuSans.ttf",
                "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                "/usr/share/fonts/noto/NotoSans-Regular.ttf",
            ),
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

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def load(self) -> None:
        """Load primary text, symbol fallbacks, then the terminal font."""
        primary, merge_fonts = self._find()
        if primary is None:
            logger.error("No Unicode font found -- using ImGui default (Latin-only)")
        else:
            self._load_font(primary, is_merge=False)
            for path in merge_fonts:
                self._load_font(path, is_merge=True)
            FontLoader.bold = self._load_bold()
        self._load_terminal_font()

    @staticmethod
    def _load_font(path: str, *, is_merge: bool) -> None:
        """Load ``path`` into the atlas, merged into the previous font when asked."""
        import imgui_bundle

        params = imgui_bundle.hello_imgui.FontLoadingParams()
        params.inside_assets = False
        params.merge_to_last_font = is_merge
        params.font_config.font_loader_flags = _FORCE_AUTO_HINT
        imgui_bundle.hello_imgui.load_font(path, FontLoader.BODY_SIZE, params)
        logger.info("Loaded %s font: %s", "symbol" if is_merge else "primary", path)

    @staticmethod
    def header_face() -> AbstractContextManager[None]:
        """Draw what follows in Inter Bold, or unchanged when it is not loaded."""
        return _BoldFace(FontLoader.bold)

    @staticmethod
    def _load_bold() -> imgui.ImFont | None:
        """Load Inter Bold as its own face; ``None`` when it is not packaged."""
        import imgui_bundle

        if not FontLoader.BOLD.is_file():
            return None
        params = imgui_bundle.hello_imgui.FontLoadingParams()
        params.inside_assets = False
        params.font_config.font_loader_flags = _FORCE_AUTO_HINT
        return imgui_bundle.hello_imgui.load_font(
            str(FontLoader.BOLD), FontLoader.BODY_SIZE, params
        )

    @staticmethod
    def _load_terminal_font() -> None:
        from punt_lux.display.terminal.font import TerminalFont

        TerminalFont.load()

    def _find(self) -> tuple[str | None, list[str]]:
        """Choose the first existing font from each platform candidate group."""
        candidates = self._CANDIDATES.get(platform.system(), self._CANDIDATES["Linux"])
        primary = self._first_existing(str(self.INTER), *candidates[0])
        extras = [self._first_existing(*group) for group in candidates[1:]]
        symbols = self._first_existing(str(self.SYMBOLS))
        return primary, [path for path in [symbols, *extras] if path is not None]

    @staticmethod
    def _first_existing(*candidates: str) -> str | None:
        for path in candidates:
            if Path(path).is_file():
                return path
        return None
